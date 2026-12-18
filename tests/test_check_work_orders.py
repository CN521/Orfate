"""Unit tests for tools/check_work_orders.py using synthetic temp fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

from tools.check_work_orders import (
    EXPECTED_HEADERS,
    REQUIRED_HEADER_FIELDS,
    REQUIRED_SECTIONS,
    VALID_STATUSES,
    check_work_orders,
    main,
)

FULL_WO_TEMPLATE = """\
# 工单 {wo_id}｜合成测试工单

执行人：{executor}　审核：{reviewer}
基线：{baseline}　分支：{branch}
优先级：{priority}
范围：{scope}
关联发布单：{release_ref}

## 依据
- 测试规范

## 现状
- 测试现状

## 任务
| 步骤 | 要求 | 验收证据 |
| --- | --- | --- |
| 1 | 完成示例 | 测试 |

## 不在本单范围
- 无

## 外部环境授权
无

## 完成标准（DoD）
- 检查通过

## 回报格式
按模板回报

## 审核记录
{review_body}

## 修订记录
| 修订号 | 日期 | 修订人 | 变更内容 | 原因 |
| --- | --- | --- | --- | --- |
| r0 | 2026-12-18 | Claude | 首次下发 | — |
"""


def _make_row(**overrides: str) -> dict[str, str]:
    row = {
        "编号": "WO01",
        "标题": "示例工单",
        "标记": "",
        "工单位置": "[WO01](WO01-sample-task.md)",
        "执行人": "Antigravity",
        "审核": "Claude",
        "优先级": "P1",
        "状态": "进行中",
        "受阻标记": "—",
        "依赖": "—",
        "基线": "f821995",
        "最终提交": "—",
        "PR": "—",
        "审核结论": "—",
        "验收": "—",
        "下发日期": "2026-12-18",
        "合并日期": "—",
        "发布单": "—",
        "关闭日期": "—",
        "返工次数": "0",
    }
    row.update(overrides)
    return row


def _write_ledger(
    work_orders_dir: Path,
    rows: list[dict[str, str]],
    headers: tuple[str, ...] = EXPECTED_HEADERS,
    extra_tail: str = "",
) -> Path:
    work_orders_dir.mkdir(parents=True, exist_ok=True)
    header_line = "| " + " | ".join(headers) + " |"
    sep_line = "| " + " | ".join("---" for _ in headers) + " |"
    body_lines = ["| " + " | ".join(row[col] for col in headers) + " |" for row in rows]
    parts = ["# 工单台账", "", header_line, sep_line, *body_lines]
    if extra_tail:
        parts.append(extra_tail)
    content = "\n".join(parts)
    readme = work_orders_dir / "README.md"
    readme.write_text(content + "\n", encoding="utf-8")
    return readme


def _write_full_wo(
    work_orders_dir: Path,
    filename: str = "WO01-sample-task.md",
    wo_id: str = "WO01",
    executor: str = "Antigravity",
    reviewer: str = "Claude",
    baseline: str = "main = f821995",
    branch: str = "antigravity/wo01-sample",
    priority: str = "P1",
    scope: str = "仅本地测试",
    release_ref: str = "无",
    review_body: str = "（待审核）",
) -> Path:
    work_orders_dir.mkdir(parents=True, exist_ok=True)
    path = work_orders_dir / filename
    path.write_text(
        FULL_WO_TEMPLATE.format(
            wo_id=wo_id,
            executor=executor,
            reviewer=reviewer,
            baseline=baseline,
            branch=branch,
            priority=priority,
            scope=scope,
            release_ref=release_ref,
            review_body=review_body,
        ),
        encoding="utf-8",
    )
    return path


def _setup_repo(tmp_path: Path) -> tuple[Path, Path, Path]:
    repo_root = tmp_path / "repo"
    docs_dir = repo_root / "docs"
    work_orders_dir = docs_dir / "work-orders"
    releases_dir = docs_dir / "releases"
    work_orders_dir.mkdir(parents=True)
    releases_dir.mkdir(parents=True)
    return repo_root, work_orders_dir, releases_dir


def test_file_naming_valid_passes(tmp_path: Path) -> None:
    _, wo_dir, _ = _setup_repo(tmp_path)
    _write_ledger(
        wo_dir,
        [
            _make_row(编号="WO09", 工单位置="[WO09](WO09-P0-merge.md)"),
            _make_row(编号="WO10", 工单位置="[WO10](WO10-check-v2.md)"),
        ],
    )
    _write_full_wo(wo_dir, filename="WO09-P0-merge.md", wo_id="WO09")
    _write_full_wo(wo_dir, filename="WO10-check-v2.md", wo_id="WO10")

    assert check_work_orders(wo_dir) == []


@pytest.mark.parametrize(
    "bad_name",
    ["WO1-short.md", "WO02-中文.md", "notes.md", "WO02_underscore.md"],
)
def test_file_naming_invalid_fails(tmp_path: Path, bad_name: str) -> None:
    _, wo_dir, _ = _setup_repo(tmp_path)
    _write_ledger(wo_dir, [_make_row(编号="WO01")])
    _write_full_wo(wo_dir, filename="WO01-sample-task.md", wo_id="WO01")
    (wo_dir / bad_name).write_text("# invalid\n", encoding="utf-8")

    errors = check_work_orders(wo_dir)
    assert any(bad_name in err and "文件名" in err for err in errors)


def test_contiguity_and_uniqueness_valid_passes(tmp_path: Path) -> None:
    _, wo_dir, _ = _setup_repo(tmp_path)
    _write_ledger(
        wo_dir,
        [
            _make_row(编号="WO05", 工单位置="[WO05](WO05-first.md)"),
            _make_row(编号="WO06", 工单位置="[WO06](WO06-second.md)"),
            _make_row(编号="WO07", 工单位置="[WO07](WO07-third.md)"),
        ],
    )
    _write_full_wo(wo_dir, filename="WO05-first.md", wo_id="WO05")
    _write_full_wo(wo_dir, filename="WO06-second.md", wo_id="WO06")
    _write_full_wo(wo_dir, filename="WO07-third.md", wo_id="WO07")

    assert check_work_orders(wo_dir) == []


def test_contiguity_gap_fails(tmp_path: Path) -> None:
    _, wo_dir, _ = _setup_repo(tmp_path)
    _write_ledger(
        wo_dir,
        [
            _make_row(编号="WO01", 工单位置="[WO01](WO01-first.md)"),
            _make_row(编号="WO03", 工单位置="[WO03](WO03-third.md)"),
        ],
    )
    _write_full_wo(wo_dir, filename="WO01-first.md", wo_id="WO01")
    _write_full_wo(wo_dir, filename="WO03-third.md", wo_id="WO03")

    errors = check_work_orders(wo_dir)
    assert any("不连续" in err and "WO02" in err for err in errors)


def test_duplicate_ledger_number_fails(tmp_path: Path) -> None:
    _, wo_dir, _ = _setup_repo(tmp_path)
    _write_ledger(
        wo_dir,
        [
            _make_row(编号="WO01", 工单位置="[WO01](WO01-first.md)"),
            _make_row(编号="WO01", 工单位置="[WO01](WO01-first.md)"),
        ],
    )
    _write_full_wo(wo_dir, filename="WO01-first.md", wo_id="WO01")

    errors = check_work_orders(wo_dir)
    assert any("重复" in err and "WO01" in err for err in errors)


def test_duplicate_file_number_fails(tmp_path: Path) -> None:
    _, wo_dir, _ = _setup_repo(tmp_path)
    _write_ledger(wo_dir, [_make_row(编号="WO01")])
    _write_full_wo(wo_dir, filename="WO01-alpha.md", wo_id="WO01")
    _write_full_wo(wo_dir, filename="WO01-beta.md", wo_id="WO01")

    errors = check_work_orders(wo_dir)
    assert any("WO01" in err and "重复" in err for err in errors)


def test_ledger_ignores_trailing_tables_passes(tmp_path: Path) -> None:
    _, wo_dir, _ = _setup_repo(tmp_path)
    tail = "\n## 附表\n\n| 列A | 列B |\n| --- | --- |\n| 1 | 2 |\n"
    _write_ledger(wo_dir, [_make_row()], extra_tail=tail)
    _write_full_wo(wo_dir)

    assert check_work_orders(wo_dir) == []


def test_ledger_missing_readme_fails(tmp_path: Path) -> None:
    _, wo_dir, _ = _setup_repo(tmp_path)
    _write_full_wo(wo_dir)

    errors = check_work_orders(wo_dir)
    assert any("README.md 不存在" in err for err in errors)


def test_ledger_bad_headers_fails(tmp_path: Path) -> None:
    _, wo_dir, _ = _setup_repo(tmp_path)
    bad_headers = EXPECTED_HEADERS[:-1]
    _write_ledger(wo_dir, [_make_row()], headers=bad_headers)
    _write_full_wo(wo_dir)

    errors = check_work_orders(wo_dir)
    assert any("列头" in err and "返工次数" in err for err in errors)


def test_ledger_row_wrong_column_count_fails(tmp_path: Path) -> None:
    _, wo_dir, _ = _setup_repo(tmp_path)
    readme = _write_ledger(wo_dir, [_make_row()])
    content = readme.read_text(encoding="utf-8") + "| WO02 | 少列 |\n"
    readme.write_text(content, encoding="utf-8")
    _write_full_wo(wo_dir)

    errors = check_work_orders(wo_dir)
    assert any("期望 20 列" in err for err in errors)


def test_mapping_missing_file_for_unmarked_row_fails(tmp_path: Path) -> None:
    _, wo_dir, _ = _setup_repo(tmp_path)
    _write_ledger(wo_dir, [_make_row(编号="WO01", 标记="")])

    errors = check_work_orders(wo_dir)
    assert any("WO01" in err and "缺少对应文件" in err for err in errors)


def test_mapping_unregistered_file_fails(tmp_path: Path) -> None:
    _, wo_dir, _ = _setup_repo(tmp_path)
    _write_ledger(wo_dir, [_make_row(编号="WO01")])
    _write_full_wo(wo_dir, filename="WO01-sample-task.md", wo_id="WO01")
    _write_full_wo(wo_dir, filename="WO02-orphan.md", wo_id="WO02")

    errors = check_work_orders(wo_dir)
    assert any("WO02-orphan.md" in err and "未在台账" in err for err in errors)


def test_all_valid_statuses_pass(tmp_path: Path) -> None:
    _, wo_dir, _ = _setup_repo(tmp_path)
    rows: list[dict[str, str]] = []
    for idx, status in enumerate(sorted(VALID_STATUSES), start=1):
        wo_id = f"WO{idx:02d}"
        filename = f"{wo_id}-status-check.md"
        conclusion = "通过（r0）" if status == "已关闭" else "—"
        rows.append(
            _make_row(
                编号=wo_id,
                状态=status,
                审核结论=conclusion,
                工单位置=f"[{wo_id}]({filename})",
            )
        )
        _write_full_wo(
            wo_dir,
            filename=filename,
            wo_id=wo_id,
            review_body="审核通过" if status == "已关闭" else "（待审核）",
        )
    _write_ledger(wo_dir, rows)

    assert check_work_orders(wo_dir) == []


def test_invalid_status_fails(tmp_path: Path) -> None:
    _, wo_dir, _ = _setup_repo(tmp_path)
    _write_ledger(wo_dir, [_make_row(状态="已完成")])
    _write_full_wo(wo_dir)

    errors = check_work_orders(wo_dir)
    assert any("状态" in err and "已完成" in err for err in errors)


@pytest.mark.parametrize("missing_field", REQUIRED_HEADER_FIELDS)
def test_unmarked_missing_required_field_fails(
    tmp_path: Path, missing_field: str
) -> None:
    _, wo_dir, _ = _setup_repo(tmp_path)
    _write_ledger(wo_dir, [_make_row()])
    wo_path = _write_full_wo(wo_dir)
    text = wo_path.read_text(encoding="utf-8")
    filtered_lines = [
        line for line in text.splitlines() if f"{missing_field}：" not in line
    ]
    if len(filtered_lines) == len(text.splitlines()):
        # Field shares a line with another field; strip only that key:value segment.
        updated = text.replace(f"{missing_field}：", "其他说明：")
        wo_path.write_text(updated, encoding="utf-8")
    else:
        wo_path.write_text("\n".join(filtered_lines) + "\n", encoding="utf-8")

    errors = check_work_orders(wo_dir)
    assert any(missing_field in err and "缺少必填字段" in err for err in errors)


@pytest.mark.parametrize("missing_section", REQUIRED_SECTIONS)
def test_unmarked_missing_required_section_fails(
    tmp_path: Path, missing_section: str
) -> None:
    _, wo_dir, _ = _setup_repo(tmp_path)
    _write_ledger(wo_dir, [_make_row()])
    wo_path = _write_full_wo(wo_dir)
    text = wo_path.read_text(encoding="utf-8")
    heading = (
        "## 完成标准（DoD）"
        if missing_section == "完成标准"
        else f"## {missing_section}"
    )
    wo_path.write_text(text.replace(heading, "## 其他段落"), encoding="utf-8")

    errors = check_work_orders(wo_dir)
    assert any(missing_section in err and "缺少必填段落" in err for err in errors)


def test_distinct_and_unidentifiable_parties_pass(tmp_path: Path) -> None:
    _, wo_dir, _ = _setup_repo(tmp_path)
    _write_ledger(
        wo_dir,
        [
            _make_row(编号="WO01", 执行人="Codex", 审核="Claude + Antigravity"),
            _make_row(
                编号="WO02",
                工单位置="[WO02](WO02-unknown-reviewer.md)",
                执行人="Codex",
                审核="—",
            ),
        ],
    )
    _write_full_wo(
        wo_dir,
        filename="WO01-sample-task.md",
        wo_id="WO01",
        executor="Codex（开发）",
        reviewer="Claude + Antigravity",
    )
    _write_full_wo(
        wo_dir,
        filename="WO02-unknown-reviewer.md",
        wo_id="WO02",
        executor="Codex",
        reviewer="—",
    )

    assert check_work_orders(wo_dir) == []


def test_same_executor_and_reviewer_in_ledger_and_file_fails(
    tmp_path: Path,
) -> None:
    _, wo_dir, _ = _setup_repo(tmp_path)
    _write_ledger(wo_dir, [_make_row(执行人="Claude", 审核="Claude")])
    _write_full_wo(wo_dir, executor="Claude（项目经理）", reviewer="Codex + Claude")

    errors = check_work_orders(wo_dir)
    assert any("README.md" in err and "同一方" in err for err in errors)
    assert any("WO01-sample-task.md" in err and "同一方" in err for err in errors)


def test_closed_unmarked_valid_passes(tmp_path: Path) -> None:
    _, wo_dir, _ = _setup_repo(tmp_path)
    _write_ledger(
        wo_dir,
        [_make_row(状态="已关闭", 审核结论="通过（r0，审核提交 abc1234）")],
    )
    _write_full_wo(wo_dir, review_body="### r0\n结论：通过")

    assert check_work_orders(wo_dir) == []


@pytest.mark.parametrize("bad_conclusion", ["—", "需修改", "未通过", "阻断"])
def test_closed_without_pass_conclusion_fails(
    tmp_path: Path, bad_conclusion: str
) -> None:
    _, wo_dir, _ = _setup_repo(tmp_path)
    _write_ledger(wo_dir, [_make_row(状态="已关闭", 审核结论=bad_conclusion)])
    _write_full_wo(wo_dir, review_body="### r0\n已审核")

    errors = check_work_orders(wo_dir)
    assert any("审核结论必须包含「通过」" in err for err in errors)


def test_closed_with_empty_review_section_fails(tmp_path: Path) -> None:
    _, wo_dir, _ = _setup_repo(tmp_path)
    _write_ledger(wo_dir, [_make_row(状态="已关闭", 审核结论="通过")])
    _write_full_wo(wo_dir, review_body="（空）")

    errors = check_work_orders(wo_dir)
    assert any("非空「审核记录」" in err for err in errors)


def test_marker_historical_valid_passes_and_missing_target_fails(
    tmp_path: Path,
) -> None:
    repo_root, wo_dir, _ = _setup_repo(tmp_path)
    acceptance_file = repo_root / "acceptance" / "WO01-HIST.md"
    acceptance_file.parent.mkdir(parents=True)
    acceptance_file.write_text("# 历史工单\n", encoding="utf-8")

    _write_ledger(
        wo_dir,
        [
            _make_row(
                编号="WO01",
                标记="历史补登",
                工单位置="[WO01-HIST](../../acceptance/WO01-HIST.md)",
                状态="已关闭",
                审核="—",
                审核结论="—",
            )
        ],
    )
    assert check_work_orders(wo_dir) == []

    _write_ledger(
        wo_dir,
        [
            _make_row(
                编号="WO01",
                标记="历史补登",
                工单位置="[missing](../../acceptance/MISSING.md)",
                状态="已关闭",
                审核="—",
                审核结论="—",
            )
        ],
    )
    errors = check_work_orders(wo_dir)
    assert any("历史补登" in err and "存在的文件" in err for err in errors)


def test_marker_reserved_passes_and_violations_fail(tmp_path: Path) -> None:
    _, wo_dir, _ = _setup_repo(tmp_path)
    reserved_ok = _make_row(
        编号="WO01",
        标记="预留",
        工单位置="—",
        执行人="—",
        审核="—",
        优先级="—",
        状态="草拟",
        受阻标记="受阻：前置待定",
        依赖="WO00",
        基线="—",
        最终提交="—",
        PR="—",
        审核结论="—",
        验收="—",
        下发日期="—",
        合并日期="—",
        发布单="—",
        关闭日期="—",
        返工次数="—",
    )
    _write_ledger(wo_dir, [reserved_ok])
    assert check_work_orders(wo_dir) == []

    bad_reserved = _make_row(**{**reserved_ok, "状态": "已下发", "执行人": "Codex"})
    _write_ledger(wo_dir, [bad_reserved])
    _write_full_wo(wo_dir, filename="WO01-stray.md", wo_id="WO01")
    errors = check_work_orders(wo_dir)
    assert any("不应存在工单文件" in err for err in errors)
    assert any("必须为「草拟」" in err for err in errors)
    assert any("必须为「—」" in err for err in errors)


def test_marker_pre_spec_passes_and_violations_fail(tmp_path: Path) -> None:
    _, wo_dir, _ = _setup_repo(tmp_path)
    pre_row = _make_row(
        编号="WO01",
        标记="规范前下发",
        工单位置="[WO01](WO01-legacy-open.md)",
        状态="已下发",
    )
    _write_ledger(wo_dir, [pre_row])
    legacy_path = wo_dir / "WO01-legacy-open.md"
    legacy_path.write_text(
        "# 工单 WO01｜旧格式\n\n执行人：Codex\n审核：Claude\n",
        encoding="utf-8",
    )
    assert check_work_orders(wo_dir) == []

    # Closed 规范前下发 requires both passing conclusion and 审核记录 section.
    _write_ledger(
        wo_dir,
        [{**pre_row, "状态": "已关闭", "审核结论": "通过"}],
    )
    errors_missing_review = check_work_orders(wo_dir)
    assert any("审核记录" in err for err in errors_missing_review)

    legacy_path.write_text(
        "# 工单 WO01｜旧格式\n\n执行人：Codex\n审核：Claude\n\n## 审核记录\n结论：通过\n",
        encoding="utf-8",
    )
    assert check_work_orders(wo_dir) == []

    legacy_path.unlink()
    errors_missing_file = check_work_orders(wo_dir)
    assert any(
        "规范前下发" in err and "缺少对应文件" in err for err in errors_missing_file
    )


def test_marker_external_doc_passes_and_invalid_fails(tmp_path: Path) -> None:
    repo_root, wo_dir, _ = _setup_repo(tmp_path)
    copy_file = repo_root / "docs" / "upgrade" / "WO01-gap.md"
    copy_file.parent.mkdir(parents=True)
    copy_file.write_text("# 副本\n", encoding="utf-8")

    _write_ledger(
        wo_dir,
        [
            _make_row(
                编号="WO01",
                标记="外部文档",
                工单位置="[WO01 副本](../upgrade/WO01-gap.md)",
                状态="已关闭",
                审核="—",
                审核结论="—",
            ),
            _make_row(
                编号="WO02",
                标记="外部文档",
                工单位置="`Orfate-private/work-orders/WO02.md`",
                状态="已下发",
                审核="Claude",
            ),
        ],
    )
    assert check_work_orders(wo_dir) == []

    _write_ledger(
        wo_dir,
        [
            _make_row(
                编号="WO01",
                标记="外部文档",
                工单位置="—",
                状态="已下发",
            )
        ],
    )
    errors = check_work_orders(wo_dir)
    assert any("外部文档" in err and "私有仓库路径" in err for err in errors)


def test_invalid_marker_fails(tmp_path: Path) -> None:
    _, wo_dir, _ = _setup_repo(tmp_path)
    _write_ledger(wo_dir, [_make_row(标记="临时")])
    _write_full_wo(wo_dir)

    errors = check_work_orders(wo_dir)
    assert any("标记" in err and "临时" in err for err in errors)


def test_releases_check_passes_and_missing_fails(tmp_path: Path) -> None:
    _, wo_dir, releases_dir = _setup_repo(tmp_path)
    (releases_dir / "README.md").write_text("# 发布单\n", encoding="utf-8")
    (releases_dir / "RO01-staging-release.md").write_text(
        "# 发布单 RO01\n", encoding="utf-8"
    )
    _write_ledger(
        wo_dir,
        [_make_row(发布单="[RO01](../releases/RO01-staging-release.md)")],
    )
    _write_full_wo(wo_dir, release_ref="RO01")

    assert check_work_orders(wo_dir, releases_dir=releases_dir) == []

    # Without --releases, RO99 is not checked.
    _write_ledger(wo_dir, [_make_row(发布单="RO99")])
    _write_full_wo(wo_dir, release_ref="RO88")
    assert check_work_orders(wo_dir, releases_dir=None) == []

    # With --releases, missing RO99 and RO88 fail.
    errors = check_work_orders(wo_dir, releases_dir=releases_dir)
    assert any("RO99" in err and "不存在" in err for err in errors)
    assert any("RO88" in err and "不存在" in err for err in errors)

    # Nonexistent --releases directory fails cleanly.
    dir_errors = check_work_orders(wo_dir, releases_dir=tmp_path / "missing-ro")
    assert any("发布单目录不存在" in err for err in dir_errors)


def test_cli_main_exit_codes_and_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, wo_dir, releases_dir = _setup_repo(tmp_path)
    _write_ledger(wo_dir, [_make_row()])
    _write_full_wo(wo_dir)

    rc_ok = main(["--work-orders", str(wo_dir), "--releases", str(releases_dir)])
    captured_ok = capsys.readouterr()
    assert rc_ok == 0
    assert "Verified 1 ledger entries and 1 work order files." in captured_ok.out

    _write_ledger(wo_dir, [_make_row(状态="非法状态")])
    rc_fail = main(["--work-orders", str(wo_dir), "--releases", str(releases_dir)])
    captured_fail = capsys.readouterr()
    assert rc_fail == 1
    assert "非法状态" in captured_fail.err
