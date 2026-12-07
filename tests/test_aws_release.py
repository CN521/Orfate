import json
from pathlib import Path

import pytest

from infra.aws import release

AWS = Path(__file__).resolve().parents[1] / "infra" / "aws"
COMMIT = "a" * 40
IMAGE = "registry.example/orfate@sha256:" + "b" * 64


def template(name):
    return json.loads((AWS / f"{name}.json").read_text(encoding="utf-8"))["Resources"]


def test_aws_ingress_and_beat_capacity():
    foundation, services = template("foundation"), template("services")
    assert not foundation["Database"]["Properties"]["PubliclyAccessible"]
    assert foundation["Redis"]["Properties"]["TransitEncryptionEnabled"]
    assert foundation["PrivateAlb"]["Properties"]["Scheme"] == "internal"
    public = services["StorefrontRoute"]["Properties"]
    assert public["Conditions"] == [
        {
            "Field": "path-pattern",
            "PathPatternConfig": {"Values": ["/proxy/v1/*", "/webhooks/shopify"]},
        }
    ]
    for unit in release.SERVICES:
        properties = services[unit + "Service"]["Properties"]
        assert (
            properties["NetworkConfiguration"]["AwsvpcConfiguration"]["AssignPublicIp"]
            == "DISABLED"
        )
    beat = services["BeatService"]["Properties"]
    assert beat["DesiredCount"] == {"Fn::If": ["Enabled", 1, 0]}
    assert beat["DeploymentConfiguration"]["MaximumPercent"] == 100
    assert beat["DeploymentConfiguration"]["MinimumHealthyPercent"] == 0


def test_cloudwatch_publish_policy_is_scoped_to_each_sns_topic():
    foundation = template("foundation")
    policies = {
        name: resource
        for name, resource in foundation.items()
        if resource["Type"] in {"AWS::SNS::TopicPolicy", "AWS::SNS::TopicInlinePolicy"}
    }
    assert set(policies) == {
        "CloudWatchPublishUrgentPolicy",
        "CloudWatchPublishImportantPolicy",
    }
    for topic in ("Urgent", "Important"):
        policy = policies[f"CloudWatchPublish{topic}Policy"]["Properties"]
        (statement,) = policy["PolicyDocument"]["Statement"]
        assert policy["TopicArn"] == statement["Resource"] == {"Ref": topic}
        assert statement["Principal"] == {"Service": "cloudwatch.amazonaws.com"}
        assert statement["Action"] == "sns:Publish"
        assert statement["Condition"]["StringEquals"]["aws:SourceAccount"] == {
            "Ref": "AWS::AccountId"
        }


def test_worker_health_check_allows_celery_import_on_fargate():
    worker = template("services")["WorkerTask"]["Properties"]
    health = worker["ContainerDefinitions"][0]["HealthCheck"]
    # The app import took over seven seconds on a 0.5 vCPU staging task.
    assert health["Timeout"] >= 15
    assert health["Timeout"] < health["Interval"]


def test_storefront_feature_flags_default_off_and_guard_reading_key():
    doc = json.loads((AWS / "services.json").read_text(encoding="utf-8"))
    for key in (
        "StorefrontAccountsEnabled",
        "StorefrontCommerceEnabled",
        "ReadingAiEnabled",
        "StorefrontVerifyEnabled",
        "KlaviyoOutreachEnabled",
    ):
        assert doc["Parameters"][key]["Default"] == "false"
        assert doc["Parameters"][key]["AllowedValues"] == ["true", "false"]
    for task in ("StorefrontTask", "AdminTask", "WorkerTask"):
        secrets = doc["Resources"][task]["Properties"]["ContainerDefinitions"][0][
            "Secrets"
        ]
        guarded = [
            item
            for item in secrets
            if isinstance(item, dict)
            and "Fn::If" in item
            and item["Fn::If"][0] == "StorefrontCommerce"
            and item["Fn::If"][1]["Name"] == "ORFATE_LOCAL_READING_KEY"
            and item["Fn::If"][2] == {"Ref": "AWS::NoValue"}
        ]
        assert len(guarded) == 1
    worker_secrets = doc["Resources"]["WorkerTask"]["Properties"][
        "ContainerDefinitions"
    ][0]["Secrets"]
    ai_guarded = [
        item
        for item in worker_secrets
        if isinstance(item, dict)
        and "Fn::If" in item
        and item["Fn::If"][0] == "ReadingAi"
        and item["Fn::If"][1]["Name"] == "ORFATE_AI_API_KEY"
        and item["Fn::If"][2] == {"Ref": "AWS::NoValue"}
    ]
    assert len(ai_guarded) == 1
    klaviyo_guarded = [
        item
        for item in worker_secrets
        if isinstance(item, dict)
        and "Fn::If" in item
        and item["Fn::If"][0] == "KlaviyoOutreach"
        and item["Fn::If"][1]["Name"] == "ORFATE_KLAVIYO_API_KEY"
        and item["Fn::If"][2] == {"Ref": "AWS::NoValue"}
    ]
    assert len(klaviyo_guarded) == 1
    for task in ("StorefrontTask", "AdminTask"):
        task_secrets = doc["Resources"][task]["Properties"]["ContainerDefinitions"][0][
            "Secrets"
        ]
        verify_guarded = [
            item
            for item in task_secrets
            if isinstance(item, dict)
            and "Fn::If" in item
            and item["Fn::If"][0] == "StorefrontVerify"
            and item["Fn::If"][1]["Name"] == "ORFATE_LOCAL_PIECE_LOOKUP_KEY"
            and item["Fn::If"][2] == {"Ref": "AWS::NoValue"}
        ]
        assert len(verify_guarded) == 1


def test_storage_key_allows_cloudwatch_alarms_for_encrypted_sns():
    key = template("foundation-prerequisites")["StorageKey"]["Properties"]
    statements = key["KeyPolicy"]["Statement"]
    cw = [
        stmt
        for stmt in statements
        if stmt.get("Principal") == {"Service": "cloudwatch.amazonaws.com"}
    ]
    assert len(cw) == 1
    assert set(cw[0]["Action"]) == {"kms:Decrypt", "kms:GenerateDataKey*"}
    assert cw[0]["Condition"]["StringEquals"]["aws:SourceAccount"] == {
        "Ref": "AWS::AccountId"
    }
    assert cw[0]["Condition"]["ArnLike"]["aws:SourceArn"] == {
        "Fn::Sub": "arn:${AWS::Partition}:cloudwatch:${AWS::Region}:${AWS::AccountId}:alarm:*"
    }


def test_change_stack_compacts_template_and_preserves_stack_tags(monkeypatch):
    captured = {}

    def fake_command(*args, **_kwargs):
        captured["args"] = args
        index = args.index("--template-file")
        path = Path(args[index + 1])
        raw = path.read_bytes()
        captured["size"] = len(raw)
        captured["parsed"] = json.loads(raw.decode("utf-8"))
        return b""

    monkeypatch.setattr(
        release,
        "aws",
        lambda *_args: {
            "Stacks": [
                {
                    "Tags": [
                        {"Key": "Project", "Value": "Orfate"},
                        {"Key": "Environment", "Value": "test"},
                    ]
                }
            ]
        },
    )
    monkeypatch.setattr(release, "command", fake_command)
    release.change_stack(
        "orfate-test-services", "services.json", ActivateServices="true"
    )
    assert captured["size"] < release.CFN_DIRECT_TEMPLATE_LIMIT
    assert captured["size"] < 35_000
    assert "StorefrontService" in captured["parsed"]["Resources"]
    tags_index = captured["args"].index("--tags")
    assert captured["args"][tags_index + 1 : tags_index + 3] == (
        "Project=Orfate",
        "Environment=test",
    )


def test_change_stack_omits_tags_flag_when_stack_has_no_tags(monkeypatch):
    captured = {}

    def fake_command(*args, **_kwargs):
        captured["args"] = args
        return b""

    monkeypatch.setattr(release, "aws", lambda *_args: {"Stacks": [{"Tags": []}]})
    monkeypatch.setattr(release, "command", fake_command)
    release.change_stack(
        "orfate-test-operations", "operations.json", BackupImageUri=IMAGE
    )
    assert "--tags" not in captured["args"]


@pytest.fixture
def simulated_release(monkeypatch):
    trace = []
    for variable, value in {
        "AWS_REGION": "us-east-1",
        "ORFATE_AWS_ACCOUNT_ID": "123456789012",
        "ORFATE_AWS_FOUNDATION_STACK": "foundation",
        "ORFATE_AWS_SERVICE_STACK": "services",
        "ORFATE_AWS_OPERATIONS_STACK": "operations",
        "ORFATE_TESTED_IMAGE_DIGEST": "test-digest",
        "ORFATE_TESTED_BACKUP_DIGEST": "test-backup-digest",
    }.items():
        monkeypatch.setenv(variable, value)
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.setattr(release, "aws", lambda *_args: {"Account": "123456789012"})
    outputs = {
        "foundation": (
            {"DbId": "prod", "EcrUri": "registry.example/orfate"},
            {"EnvironmentName": "prod"},
        ),
        "services": (
            {},
            {
                "FoundationStack": "foundation",
                "ImageUri": "previous",
                "ActivateServices": "true",
            },
        ),
        "operations": (
            {},
            {"FoundationStack": "foundation", "BackupImageUri": "previous-backup"},
        ),
    }
    monkeypatch.setattr(release, "stack", lambda name: outputs[name])
    monkeypatch.setattr(release, "push_image", lambda *_args: (IMAGE, "tested"))
    monkeypatch.setattr(
        release, "create_snapshot", lambda _id: trace.append("snapshot")
    )
    monkeypatch.setattr(release, "migrate", lambda *_args: trace.append("migrate"))
    monkeypatch.setattr(release, "smoke", lambda *_args: trace.append("smoke"))

    def deploy(name, _template, **overrides):
        trace.append((name, overrides))

    monkeypatch.setattr(release, "change_stack", deploy)
    return trace


def test_production_snapshot_precedes_migration_and_deployment(simulated_release):
    release.release("prod", COMMIT)
    assert simulated_release[:2] == ["snapshot", "migrate"]
    assert simulated_release[2:] == [
        ("services", {"ImageUri": IMAGE, "ActivateServices": "true"}),
        "smoke",
        ("operations", {"BackupImageUri": IMAGE}),
    ]


def test_failed_smoke_restores_previous_images(simulated_release, monkeypatch):
    def fail(*_args):
        raise RuntimeError("unhealthy")

    monkeypatch.setattr(release, "smoke", fail)
    with pytest.raises(RuntimeError, match="unhealthy"):
        release.release("prod", COMMIT)
    assert simulated_release[-2:] == [
        ("services", {"ImageUri": "previous", "ActivateServices": "true"}),
        ("operations", {"BackupImageUri": "previous-backup"}),
    ]


def test_region_mismatch_stops_before_aws(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    monkeypatch.setattr(
        release, "aws", lambda *_args: pytest.fail("AWS must not be called")
    )
    with pytest.raises(ValueError, match="United States"):
        release.release("prod", COMMIT)


def test_storefront_runtime_role_is_read_only_for_piece_photos():
    resources = template("services")
    role = resources["StorefrontRuntimeRole"]["Properties"]
    (policy,) = role["Policies"]
    assert policy["PolicyName"] == "ReadPrivatePiecePhotos"
    statements = policy["PolicyDocument"]["Statement"]
    assert [item["Action"] for item in statements] == ["s3:GetObject", "kms:Decrypt"]
    assert statements[0]["Resource"]["Fn::Sub"][0].endswith("/intake/piece-photos/*")
    assert statements[1]["Resource"] == {"Ref": "IntakeMediaKeyArn"}
    task = resources["StorefrontTask"]["Properties"]
    assert task["TaskRoleArn"] == {"Fn::GetAtt": ["StorefrontRuntimeRole", "Arn"]}
    env_names = {
        item["Name"] for item in task["ContainerDefinitions"][0]["Environment"]
    }
    assert "ORFATE_INTAKE_MEDIA_BUCKET" in env_names
