"""Validate Orfate work orders, ledger, and release references (Appendix B)."""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

EXPECTED_HEADERS: tuple[str, ...] = (
    "编号",
    "标题",
    "标记",
    "工单位置",
    "执行人",
    "审核",
    "优先级",
    "状态",
    "受阻标记",
    "依赖",
    "基线",
    "最终提交",
    "PR",
    "审核结论",
    "验收",
    "下发日期",
    "合并日期",
    "发布单",
    "关闭日期",
    "返工次数",
)

VALID_STATUSES: frozenset[str] = frozenset(
    {
        "草拟",
        "已下发",
        "进行中",
        "待设计审核",
        "待交付审核",
        "待合并",
        "已合并",
        "待发布",
        "待验收",
        "已关闭",
        "返工中",
        "已取消",
    }
)

VALID_MARKERS: frozenset[str] = frozenset(
    {"", "历史补登", "预留", "规范前下发", "外部文档"}
)

RESERVED_DASH_COLUMNS: tuple[str, ...] = (
    "工单位置",
    "执行人",
    "审核",
    "优先级",
    "基线",
    "最终提交",
    "PR",
    "审核结论",
    "验收",
    "下发日期",
    "合并日期",
    "发布单",
    "关闭日期",
    "返工次数",
)

REQUIRED_HEADER_FIELDS: tuple[str, ...] = (
    "执行人",
    "审核",
    "优先级",
    "基线",
    "分支",
    "范围",
)

REQUIRED_SECTIONS: tuple[str, ...] = (
    "依据",
    "现状",
    "任务",
    "不在本单范围",
    "外部环境授权",
    "完成标准",
    "回报格式",
    "审核记录",
    "修订记录",
)

KNOWN_META_KEYS: tuple[str, ...] = (
    "预计修改模块、共享资源、并行冲突风险",
    "预计修改模块",
    "复核（如需）",
    "适用规范版本",
    "截止或里程碑",
    "产品验收人",
    "关联发布单",
    "关联裁决",
    "预计规模",
    "风险等级",
    "执行人",
    "优先级",
    "审核",
    "下发",
    "基线",
    "分支",
    "范围",
    "依赖",
    "修订",
)

_META_KEYS_PATTERN = "|".join(
    re.escape(key) for key in sorted(KNOWN_META_KEYS, key=len, reverse=True)
)
META_FIELD_RE = re.compile(
    rf"(?:\*\*)?(?P<key>{_META_KEYS_PATTERN})(?:\*\*)?\s*[：:]\s*"
)

WO_FILENAME_RE = re.compile(r"^WO(\d{2,})-([A-Za-z0-9]+(?:-[A-Za-z0-9]+)*)\.md$")
WO_ID_RE = re.compile(r"^WO(\d{2,})$")
RO_FILENAME_RE = re.compile(r"^(RO\d+)(?:-.*)?\.md$")
RO_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9])RO(\d+)(?![A-Za-z0-9])")
MD_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
FENCE_RE = re.compile(r"^\s*(```|~~~)")
H2_RE = re.compile(r"^##\s+([^#].*?)\s*$")
SEPARATOR_CELL_RE = re.compile(r"^:?-{3,}:?$")

PLACEHOLDER_PARTIES: frozenset[str] = frozenset(
    {"", "—", "-", "无", "不适用", "待定", "待确认", "n/a", "none"}
)
PLACEHOLDER_VALUES: frozenset[str] = frozenset({"", "—", "-", "无", "不适用"})
EMPTY_SECTION_MARKERS: frozenset[str] = frozenset(
    {"", "—", "-", "（空）", "(空)", "待填写", "待补"}
)
PRIVATE_REPO_PATH_RE = re.compile(
    r"(?:https://github\.com/CN521/Orfate-private/\S+|(?:CN521/)?Orfate-private/\S+)"
)
PASS_CONCLUSION_RE = re.compile(r"(?<![未不])通过")


@dataclass(frozen=True)
class LedgerRow:
    """Single parsed row from the main work-order ledger table."""

    line_no: int
    wo_id: str
    num: int | None
    values: dict[str, str]


@dataclass(frozen=True)
class WorkOrderDoc:
    """Parsed metadata and sections of a work-order Markdown file."""

    path: Path
    num: int
    fields: dict[str, str]
    sections: dict[str, str]


def _split_md_row(line: str) -> list[str]:
    """Split a Markdown table line into stripped cell strings."""
    stripped = line.strip()
    stripped = stripped.removeprefix("|")
    stripped = stripped.removesuffix("|")
    return [cell.strip() for cell in stripped.split("|")]


def _is_separator_row(cells: list[str]) -> bool:
    """Return True when every cell matches a Markdown table separator."""
    return bool(cells) and all(SEPARATOR_CELL_RE.match(cell) for cell in cells)


def _infer_repo_root(work_orders_dir: Path) -> Path:
    """Infer repository root relative to docs/work-orders or fallback cleanly."""
    resolved = work_orders_dir.resolve()
    if resolved.name == "work-orders" and resolved.parent.name == "docs":
        return resolved.parent.parent
    for candidate in (resolved, *resolved.parents):
        if (candidate / ".git").exists():
            return candidate
    return resolved.parent


def _extract_location_targets(cell: str) -> list[str]:
    """Extract candidate file targets from Markdown links or raw path text."""
    links = MD_LINK_RE.findall(cell)
    if links:
        targets: list[str] = []
        for raw in links:
            target = raw.strip().split()[0].split("#", 1)[0]
            if target:
                targets.append(target)
        return targets
    cleaned = cell.strip().strip("`").split("#", 1)[0].strip()
    return [cleaned] if cleaned else []


def _resolve_repo_file(target: str, base_dir: Path, repo_root: Path) -> Path | None:
    """Resolve an in-repo file path relative to base_dir or repo_root."""
    if not target or target in PLACEHOLDER_VALUES:
        return None
    if target.startswith(("http://", "https://", "mailto:")):
        return None
    root_resolved = repo_root.resolve()
    candidates = [(base_dir / target).resolve()]
    if not target.startswith((".", "/")):
        candidates.append((repo_root / target).resolve())
    for candidate in candidates:
        if candidate.is_relative_to(root_resolved) and candidate.is_file():
            return candidate
    return None


def _is_private_repo_reference(cell: str) -> bool:
    """Return True if a ledger location points to the private Orfate repository."""
    if PRIVATE_REPO_PATH_RE.search(cell):
        return True
    return any(
        PRIVATE_REPO_PATH_RE.search(target)
        for target in _extract_location_targets(cell)
    )


def _extract_parties(raw: str) -> set[str]:
    """Normalize executor or reviewer strings into comparable lowercase party tokens."""
    cleaned = re.sub(r"（[^）]*）|\([^)]*\)", "", raw)
    parties: set[str] = set()
    for part in re.split(r"[+＋/、,，&]|和|与", cleaned):
        token = part.strip(" \t\r\n。；;.*`").lower()
        if token not in PLACEHOLDER_PARTIES:
            parties.add(token)
    return parties


def _strip_fenced_blocks(text: str) -> str:
    """Remove fenced code blocks from Markdown text before scanning body text."""
    kept: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if not in_fence:
            kept.append(line)
    return "\n".join(kept)


def _parse_work_order_doc(path: Path, num: int) -> WorkOrderDoc:
    """Parse header metadata fields and level-2 sections of a work order file."""
    lines = path.read_text(encoding="utf-8").splitlines()
    header_lines: list[str] = []
    sections: dict[str, list[str]] = {}
    current_section: str | None = None
    in_fence = False

    for line in lines:
        if FENCE_RE.match(line):
            in_fence = not in_fence
            if current_section is not None:
                sections[current_section].append(line)
            continue

        if not in_fence:
            heading_match = H2_RE.match(line)
            if heading_match:
                heading = heading_match.group(1).strip().rstrip("#").strip()
                current_section = heading
                sections.setdefault(current_section, [])
                continue

        if current_section is None:
            header_lines.append(line)
        else:
            sections[current_section].append(line)

    fields: dict[str, str] = {}
    for line in header_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", ">", "-", "|")):
            continue
        matches = list(META_FIELD_RE.finditer(stripped))
        for idx, match in enumerate(matches):
            key = match.group("key")
            start = match.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(stripped)
            value = stripped[start:end].strip(" \t\u3000。")
            fields[key] = value

    section_bodies = {
        name: "\n".join(body_lines) for name, body_lines in sections.items()
    }
    return WorkOrderDoc(path=path, num=num, fields=fields, sections=section_bodies)


def _find_section_body(doc: WorkOrderDoc, required_section: str) -> str | None:
    """Find required section body, allowing parenthetical suffixes on 完成标准."""
    if required_section in doc.sections:
        return doc.sections[required_section]
    if required_section == "完成标准":
        for heading, body in doc.sections.items():
            if heading.startswith(("完成标准（", "完成标准(")):
                return body
    return None


def _has_substantive_content(body: str | None) -> bool:
    """Return True if section body contains non-empty content beyond placeholders."""
    if body is None:
        return False
    without_comments = re.sub(r"<!--.*?-->", "", body, flags=re.DOTALL)
    lines = [line.strip() for line in without_comments.splitlines() if line.strip()]
    if not lines:
        return False
    return not (len(lines) == 1 and lines[0] in EMPTY_SECTION_MARKERS)


def _parse_ledger(readme_path: Path, errors: list[str]) -> list[LedgerRow] | None:
    """Parse the first Markdown table in README.md and validate §11.1 headers."""
    lines = readme_path.read_text(encoding="utf-8").splitlines()
    table_lines: list[tuple[int, str]] = []
    started = False
    for line_no, line in enumerate(lines, start=1):
        if line.strip().startswith("|"):
            started = True
            table_lines.append((line_no, line))
        elif started:
            break

    if len(table_lines) < 2:
        errors.append(f"{readme_path}: 未找到工单台账 Markdown 表格")
        return None

    header_line_no, header_line = table_lines[0]
    headers = tuple(_split_md_row(header_line))
    if headers != EXPECTED_HEADERS:
        missing = [col for col in EXPECTED_HEADERS if col not in headers]
        extra = [col for col in headers if col not in EXPECTED_HEADERS]
        details: list[str] = []
        if missing:
            details.append(f"缺少列: {', '.join(missing)}")
        if extra:
            details.append(f"多余列: {', '.join(extra)}")
        if not details:
            details.append("列顺序与规范 §11.1 不一致")
        errors.append(
            f"{readme_path}:{header_line_no}: 台账列头与 §11.1 不一致（{'；'.join(details)}）"
        )
        return None

    sep_line_no, sep_line = table_lines[1]
    sep_cells = _split_md_row(sep_line)
    if len(sep_cells) != len(EXPECTED_HEADERS) or not _is_separator_row(sep_cells):
        errors.append(f"{readme_path}:{sep_line_no}: 台账表头分隔行格式无效")
        return None

    rows: list[LedgerRow] = []
    for line_no, line in table_lines[2:]:
        cells = _split_md_row(line)
        if len(cells) != len(EXPECTED_HEADERS):
            errors.append(
                f"{readme_path}:{line_no}: 台账行共有 {len(cells)} 列，期望 {len(EXPECTED_HEADERS)} 列"
            )
            continue
        values = dict(zip(EXPECTED_HEADERS, cells, strict=True))
        wo_id = values["编号"]
        id_match = WO_ID_RE.match(wo_id)
        num = int(id_match.group(1)) if id_match else None
        if num is None:
            errors.append(
                f"{readme_path}:{line_no} ({wo_id or '空编号'}): 编号不符合 WO<两位以上数字> 格式"
            )
        rows.append(LedgerRow(line_no=line_no, wo_id=wo_id, num=num, values=values))
    return rows


def _collect_work_order_files(
    work_orders_dir: Path, errors: list[str]
) -> dict[int, WorkOrderDoc]:
    """Validate filenames in work_orders_dir and parse each work-order file."""
    docs_by_num: dict[int, WorkOrderDoc] = {}
    for entry in sorted(work_orders_dir.iterdir()):
        if entry.is_dir() or entry.name == "README.md":
            continue
        if entry.suffix.lower() != ".md":
            continue
        match = WO_FILENAME_RE.match(entry.name)
        if match is None:
            errors.append(f"{entry}: 文件名不符合 WO<两位以上数字>-<英文短名>.md 规范")
            continue
        num = int(match.group(1))
        if num in docs_by_num:
            errors.append(
                f"{entry}: 工单编号 WO{num:02d} 重复（已存在 {docs_by_num[num].path.name}）"
            )
            continue
        docs_by_num[num] = _parse_work_order_doc(entry, num)
    return docs_by_num


def _check_template_and_closed(
    row: LedgerRow,
    doc: WorkOrderDoc,
    readme_path: Path,
    errors: list[str],
    *,
    check_template: bool,
) -> None:
    """Validate template fields/sections and closed-state review requirements."""
    if check_template:
        for field_name in REQUIRED_HEADER_FIELDS:
            if not doc.fields.get(field_name, "").strip():
                errors.append(f"{doc.path}: 无标记工单缺少必填字段「{field_name}」")
        for section_name in REQUIRED_SECTIONS:
            if _find_section_body(doc, section_name) is None:
                errors.append(f"{doc.path}: 无标记工单缺少必填段落「{section_name}」")

    if row.values["状态"] == "已关闭":
        conclusion = row.values["审核结论"]
        if not PASS_CONCLUSION_RE.search(conclusion):
            errors.append(
                f"{readme_path}:{row.line_no} ({row.wo_id}): 状态为「已关闭」时审核结论必须包含「通过」"
            )
        review_body = _find_section_body(doc, "审核记录")
        if not _has_substantive_content(review_body):
            errors.append(f"{doc.path}: 状态为「已关闭」时必须包含非空「审核记录」段落")


def _check_executor_vs_reviewer(
    source_label: str,
    executor_raw: str,
    reviewer_raw: str,
    errors: list[str],
) -> None:
    """Ensure identifiable executor and reviewer parties do not overlap."""
    executors = _extract_parties(executor_raw)
    reviewers = _extract_parties(reviewer_raw)
    overlap = sorted(executors & reviewers)
    if overlap:
        errors.append(
            f"{source_label}: 执行人与审核人不能为同一方（冲突: {', '.join(overlap)}）"
        )


def _check_release_references(
    releases_dir: Path,
    work_orders_dir: Path,
    rows: list[LedgerRow] | None,
    docs_by_num: dict[int, WorkOrderDoc],
    readme_path: Path,
    errors: list[str],
) -> None:
    """Verify release orders referenced in ledger or work-order files exist."""
    if not releases_dir.is_dir():
        errors.append(f"{releases_dir}: 发布单目录不存在")
        return

    available_ids: set[str] = set()
    available_files: dict[str, Path] = {}
    for entry in sorted(releases_dir.iterdir()):
        if not entry.is_file() or entry.suffix.lower() != ".md":
            continue
        if entry.name == "README.md":
            continue
        available_files[entry.name] = entry
        match = RO_FILENAME_RE.match(entry.name)
        if match:
            available_ids.add(f"RO{int(match.group(1)[2:]):02d}")
            available_ids.add(match.group(1))

    def has_release_id(num_digits: str) -> bool:
        raw_id = f"RO{num_digits}"
        padded_id = f"RO{int(num_digits):02d}"
        return raw_id in available_ids or padded_id in available_ids

    if rows is not None:
        for row in rows:
            cell = row.values["发布单"]
            if cell in PLACEHOLDER_VALUES:
                continue
            tokens = RO_TOKEN_RE.findall(cell)
            targets = _extract_location_targets(cell)
            matched_file = False
            for target in targets:
                if target.endswith(".md"):
                    candidate = (work_orders_dir / target).resolve()
                    if (
                        candidate.is_file()
                        and candidate.parent == releases_dir.resolve()
                    ) or target in available_files:
                        matched_file = True
                    else:
                        errors.append(
                            f"{readme_path}:{row.line_no} ({row.wo_id}): 引用的发布单文件「{target}」不存在"
                        )
            for num_digits in tokens:
                if not has_release_id(num_digits):
                    errors.append(
                        f"{readme_path}:{row.line_no} ({row.wo_id}): 引用的发布单 RO{num_digits} 在 {releases_dir} 中不存在"
                    )
            if not tokens and not matched_file:
                errors.append(
                    f"{readme_path}:{row.line_no} ({row.wo_id}): 发布单字段「{cell}」未包含有效的 RO 编号或文件"
                )

    for doc in sorted(docs_by_num.values(), key=lambda item: item.num):
        content_without_code = _strip_fenced_blocks(
            doc.path.read_text(encoding="utf-8")
        )
        for num_digits in sorted(set(RO_TOKEN_RE.findall(content_without_code))):
            if not has_release_id(num_digits):
                errors.append(
                    f"{doc.path}: 引用的发布单 RO{num_digits} 在 {releases_dir} 中不存在"
                )


def check_work_orders(
    work_orders_dir: Path, releases_dir: Path | None = None
) -> list[str]:
    """Run all Appendix B checks and return a list of human-readable errors."""
    errors: list[str] = []
    if not work_orders_dir.is_dir():
        return [f"{work_orders_dir}: 工单目录不存在"]

    readme_path = work_orders_dir / "README.md"
    if not readme_path.is_file():
        errors.append(f"{readme_path}: 工单台账 README.md 不存在")
        rows: list[LedgerRow] | None = None
    else:
        rows = _parse_ledger(readme_path, errors)

    docs_by_num = _collect_work_order_files(work_orders_dir, errors)
    repo_root = _infer_repo_root(work_orders_dir)

    rows_by_num: dict[int, LedgerRow] = {}
    if rows is not None:
        for row in rows:
            if row.num is not None:
                if row.num in rows_by_num:
                    errors.append(
                        f"{readme_path}:{row.line_no} ({row.wo_id}): 台账编号 {row.wo_id} 重复"
                    )
                else:
                    rows_by_num[row.num] = row

        all_nums = sorted(set(rows_by_num) | set(docs_by_num))
        if all_nums:
            for num in range(all_nums[0], all_nums[-1] + 1):
                if num not in rows_by_num:
                    errors.append(f"{readme_path}: 工单编号不连续，缺少 WO{num:02d}")

        for num, doc in sorted(docs_by_num.items()):
            if num not in rows_by_num:
                errors.append(f"{doc.path}: 工单文件未在台账 README.md 中登记")

        for row in rows:
            label = f"{readme_path}:{row.line_no} ({row.wo_id})"
            status = row.values["状态"]
            marker = row.values["标记"]

            if status not in VALID_STATUSES:
                errors.append(f"{label}: 状态「{status}」不在合法集合中")
            if marker not in VALID_MARKERS:
                errors.append(f"{label}: 标记「{marker}」不在合法集合中")

            _check_executor_vs_reviewer(
                label,
                row.values["执行人"],
                row.values["审核"],
                errors,
            )

            doc = docs_by_num.get(row.num) if row.num is not None else None

            if marker == "历史补登":
                location = row.values["工单位置"]
                targets = _extract_location_targets(location)
                if not any(
                    _resolve_repo_file(target, work_orders_dir, repo_root) is not None
                    for target in targets
                ):
                    errors.append(
                        f"{label}: 历史补登工单的「工单位置」未指向仓库内存在的文件（当前: {location}）"
                    )
            elif marker == "预留":
                if doc is not None:
                    errors.append(
                        f"{label}: 预留编号不应存在工单文件 {doc.path.name}（下发时应去掉预留标记）"
                    )
                if status != "草拟":
                    errors.append(
                        f"{label}: 预留工单状态必须为「草拟」（当前: {status}）"
                    )
                for col in RESERVED_DASH_COLUMNS:
                    if row.values[col] != "—":
                        errors.append(
                            f"{label}: 预留工单字段「{col}」必须为「—」（当前: {row.values[col]}）"
                        )
            elif marker == "规范前下发":
                if doc is None:
                    errors.append(
                        f"{label}: 规范前下发工单缺少对应文件 {row.wo_id}-*.md"
                    )
                else:
                    _check_template_and_closed(
                        row, doc, readme_path, errors, check_template=False
                    )
            elif marker == "外部文档":
                location = row.values["工单位置"]
                targets = _extract_location_targets(location)
                has_local = any(
                    _resolve_repo_file(target, work_orders_dir, repo_root) is not None
                    for target in targets
                )
                if not has_local and not _is_private_repo_reference(location):
                    errors.append(
                        f"{label}: 外部文档工单的「工单位置」必须指向仓库内副本或私有仓库路径（当前: {location}）"
                    )
            elif marker == "":
                if doc is None:
                    errors.append(f"{label}: 无标记工单缺少对应文件 {row.wo_id}-*.md")
                else:
                    _check_template_and_closed(
                        row, doc, readme_path, errors, check_template=True
                    )

    for doc in sorted(docs_by_num.values(), key=lambda item: item.num):
        _check_executor_vs_reviewer(
            str(doc.path),
            doc.fields.get("执行人", ""),
            doc.fields.get("审核", ""),
            errors,
        )

    if releases_dir is not None:
        _check_release_references(
            releases_dir=releases_dir,
            work_orders_dir=work_orders_dir,
            rows=rows,
            docs_by_num=docs_by_num,
            readme_path=readme_path,
            errors=errors,
        )

    return errors


def build_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser for work-order verification."""
    parser = argparse.ArgumentParser(
        description="校验 Orfate 工单文件、台账与发布单引用（开发流程规范附录 B）"
    )
    parser.add_argument(
        "--work-orders",
        type=Path,
        default=Path("docs/work-orders"),
        help="工单目录路径（默认 docs/work-orders）",
    )
    parser.add_argument(
        "--releases",
        type=Path,
        default=None,
        help="可选发布单目录路径（如 docs/releases）",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    args = build_parser().parse_args(argv)
    errors = check_work_orders(
        work_orders_dir=args.work_orders,
        releases_dir=args.releases,
    )
    if errors:
        for err in errors:
            print(err, file=sys.stderr)
        return 1

    readme_path = args.work_orders / "README.md"
    rows = _parse_ledger(readme_path, [])
    docs = _collect_work_order_files(args.work_orders, [])
    row_count = len(rows) if rows is not None else 0
    print(f"Verified {row_count} ledger entries and {len(docs)} work order files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
