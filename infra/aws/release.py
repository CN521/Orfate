"""Promote the already-tested image to one explicitly configured AWS environment."""

import argparse
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REGIONS = {"us-east-1", "us-east-2", "us-west-1", "us-west-2"}
CFN_DIRECT_TEMPLATE_LIMIT = 51_200
SERVICES = ("Storefront", "Admin", "Intake", "Worker", "Beat")
REGISTER_FIELDS = {
    "family",
    "taskRoleArn",
    "executionRoleArn",
    "networkMode",
    "containerDefinitions",
    "volumes",
    "placementConstraints",
    "requiresCompatibilities",
    "cpu",
    "memory",
    "pidMode",
    "ipcMode",
    "proxyConfiguration",
    "inferenceAccelerators",
    "ephemeralStorage",
    "runtimePlatform",
    "enableFaultInjection",
}


def setting(name):
    value = os.environ.get(name)
    if not value:
        raise ValueError(f"Missing release setting: {name}")
    return value


def command(*args, input_bytes=None, capture=False):
    return subprocess.run(
        args, input=input_bytes, capture_output=capture, check=True
    ).stdout


def aws(service, action, *options):
    data = command(
        "aws",
        "--no-cli-pager",
        "--output",
        "json",
        service,
        action,
        *options,
        capture=True,
    )
    return json.loads(data) if data and data.strip() else {}


def stack(name):
    result = aws("cloudformation", "describe-stacks", "--stack-name", name)["Stacks"][0]
    return (
        {item["OutputKey"]: item["OutputValue"] for item in result.get("Outputs", [])},
        {
            item["ParameterKey"]: item["ParameterValue"]
            for item in result.get("Parameters", [])
        },
    )


def compact_template(template):
    source = ROOT / "infra" / "aws" / template
    data = json.loads(source.read_text(encoding="utf-8"))
    payload = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )
    if len(payload) > CFN_DIRECT_TEMPLATE_LIMIT:
        raise ValueError(
            f"Compact template {template} exceeds {CFN_DIRECT_TEMPLATE_LIMIT} bytes"
        )
    return payload


def stack_tags(name):
    result = aws("cloudformation", "describe-stacks", "--stack-name", name)["Stacks"][0]
    return [
        f"{item['Key']}={item['Value']}"
        for item in result.get("Tags", [])
        if item.get("Key")
    ]


def change_stack(name, template, **overrides):
    payload = compact_template(template)
    tags = stack_tags(name)
    tag_args = ("--tags", *tags) if tags else ()
    with tempfile.TemporaryDirectory() as directory:
        compacted = Path(directory) / template
        compacted.write_bytes(payload)
        command(
            "aws",
            "--no-cli-pager",
            "cloudformation",
            "deploy",
            "--stack-name",
            name,
            "--template-file",
            str(compacted),
            "--capabilities",
            "CAPABILITY_IAM",
            "--no-fail-on-empty-changeset",
            *tag_args,
            "--parameter-overrides",
            *(f"{key}={value}" for key, value in overrides.items()),
        )


def push_image(repository_uri, tag, local, expected=None):
    repository = repository_uri.split("/", 1)[1]
    registry = repository_uri.split("/", 1)[0]
    existing = aws(
        "ecr",
        "describe-images",
        "--repository-name",
        repository,
        "--filter",
        "tagStatus=TAGGED",
    )
    for item in existing["imageDetails"]:
        if tag in item.get("imageTags", []):
            digest = item["imageDigest"]
            if expected and expected != digest:
                raise RuntimeError(
                    "The existing ECR image digest differs from the tested digest"
                )
            return f"{repository_uri}@{digest}", digest
    token = command("aws", "--no-cli-pager", "ecr", "get-login-password", capture=True)
    command(
        "docker",
        "login",
        "--username",
        "AWS",
        "--password-stdin",
        registry,
        input_bytes=token,
    )
    try:
        tagged = f"{repository_uri}:{tag}"
        command("docker", "tag", local, tagged)
        command("docker", "push", tagged)
    finally:
        command("docker", "logout", registry)
    image = aws(
        "ecr",
        "describe-images",
        "--repository-name",
        repository,
        "--image-ids",
        f"imageTag={tag}",
    )["imageDetails"][0]
    digest = image["imageDigest"]
    if expected and expected != digest:
        raise RuntimeError("The pushed ECR image digest differs from the tested digest")
    return f"{repository_uri}@{digest}", digest


def create_snapshot(database_id):
    run_id = setting("GITHUB_RUN_ID")
    attempt = setting("GITHUB_RUN_ATTEMPT")
    if (
        not run_id.isascii()
        or not run_id.isdecimal()
        or not attempt.isascii()
        or not attempt.isdecimal()
    ):
        raise ValueError("Invalid GitHub run identity")
    snapshot = f"orfate-release-{run_id}-{attempt}"
    aws(
        "rds",
        "create-db-snapshot",
        "--db-instance-identifier",
        database_id,
        "--db-snapshot-identifier",
        snapshot,
    )
    aws("rds", "wait", "db-snapshot-available", "--db-snapshot-identifier", snapshot)
    print(f"Production snapshot is available: {snapshot}", flush=True)


def migrate(outputs, image_uri):
    original = aws(
        "ecs", "describe-task-definition", "--task-definition", outputs["MigrationTask"]
    )
    specification = {
        key: value
        for key, value in original["taskDefinition"].items()
        if key in REGISTER_FIELDS
    }
    specification["containerDefinitions"][0]["image"] = image_uri
    definition = aws(
        "ecs", "register-task-definition", "--cli-input-json", json.dumps(specification)
    )
    arn = definition["taskDefinition"]["taskDefinitionArn"]
    try:
        network = {
            "awsvpcConfiguration": {
                "subnets": outputs["PrivateSubnets"].split(","),
                "securityGroups": [outputs["MigrationSecurity"]],
                "assignPublicIp": "DISABLED",
            }
        }
        result = aws(
            "ecs",
            "run-task",
            "--cluster",
            outputs["Cluster"],
            "--task-definition",
            arn,
            "--launch-type",
            "FARGATE",
            "--platform-version",
            "1.4.0",
            "--network-configuration",
            json.dumps(network),
        )
        if result.get("failures") or len(result["tasks"]) != 1:
            raise RuntimeError("Migration task could not be started")
        task = result["tasks"][0]["taskArn"]
        aws(
            "ecs",
            "wait",
            "tasks-stopped",
            "--cluster",
            outputs["Cluster"],
            "--tasks",
            task,
        )
        run = aws(
            "ecs", "describe-tasks", "--cluster", outputs["Cluster"], "--tasks", task
        )["tasks"][0]
        if len(run["containers"]) != 1 or run["containers"][0].get("exitCode") != 0:
            raise RuntimeError(
                "Database migration failed; inspect the migration log stream"
            )
        print("Database migration completed", flush=True)
    finally:
        aws("ecs", "deregister-task-definition", "--task-definition", arn)


def smoke(outputs, image_uri):
    names = [outputs[service + "Service"] for service in SERVICES]
    cluster = outputs["Cluster"]
    aws("ecs", "wait", "services-stable", "--cluster", cluster, "--services", *names)
    result = aws("ecs", "describe-services", "--cluster", cluster, "--services", *names)
    if result.get("failures") or len(result["services"]) != len(SERVICES):
        raise RuntimeError("A service did not resolve")
    for service in result["services"]:
        if service["runningCount"] != 1 or service["desiredCount"] != 1:
            raise RuntimeError("Expected one active task for each service")
        task = aws(
            "ecs",
            "describe-task-definition",
            "--task-definition",
            service["taskDefinition"],
        )
        if task["taskDefinition"]["containerDefinitions"][0]["image"] != image_uri:
            raise RuntimeError("A service reverted to a different image")
    for name in ("StorefrontTarget", "AdminTarget", "IntakeTarget"):
        health = aws(
            "elbv2", "describe-target-health", "--target-group-arn", outputs[name]
        )
        if not any(
            item["TargetHealth"]["State"] == "healthy"
            for item in health["TargetHealthDescriptions"]
        ):
            raise RuntimeError(f"{name} has no healthy target")
    print("Five ECS services stable; all three HTTP target groups healthy", flush=True)


def release(environment, commit):
    if setting("AWS_REGION") not in REGIONS:
        raise ValueError(
            "Choose an approved commercial AWS region in the United States"
        )
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("A full Git commit SHA is required")
    if aws("sts", "get-caller-identity")["Account"] != setting("ORFATE_AWS_ACCOUNT_ID"):
        raise ValueError("AWS account does not match the target environment")
    foundation = setting("ORFATE_AWS_FOUNDATION_STACK")
    service_stack = setting("ORFATE_AWS_SERVICE_STACK")
    operations_name = setting("ORFATE_AWS_OPERATIONS_STACK")
    foundation_outputs, foundation_parameters = stack(foundation)
    if foundation_parameters["EnvironmentName"] != environment:
        raise ValueError("Foundation belongs to a different environment")
    service_outputs, previous = stack(service_stack)
    _, previous_ops = stack(operations_name)
    if (
        previous["FoundationStack"] != foundation
        or previous_ops["FoundationStack"] != foundation
    ):
        raise ValueError("Stack references do not agree")

    expected = setting("ORFATE_TESTED_IMAGE_DIGEST") if environment == "prod" else None
    expected_backup = (
        setting("ORFATE_TESTED_BACKUP_DIGEST") if environment == "prod" else None
    )
    repository = foundation_outputs["EcrUri"]
    image_uri, digest = push_image(repository, commit, f"orfate:{commit}", expected)
    backup_tag = f"backup-{commit}"
    backup_uri, backup_digest = push_image(
        repository, backup_tag, f"orfate-backup:{commit}", expected_backup
    )
    if environment == "prod":
        create_snapshot(foundation_outputs["DbId"])
    migrate(foundation_outputs | service_outputs, image_uri)
    try:
        change_stack(
            service_stack, "services.json", ImageUri=image_uri, ActivateServices="true"
        )
        smoke(foundation_outputs | stack(service_stack)[0], image_uri)
        change_stack(operations_name, "operations.json", BackupImageUri=backup_uri)
    except Exception:
        print("Restoring the previous service and backup image settings", flush=True)
        change_stack(
            service_stack,
            "services.json",
            ImageUri=previous["ImageUri"],
            ActivateServices=previous["ActivateServices"],
        )
        change_stack(
            operations_name,
            "operations.json",
            BackupImageUri=previous_ops["BackupImageUri"],
        )
        raise
    if output := os.environ.get("GITHUB_OUTPUT"):
        with Path(output).open("a", encoding="utf-8") as stream:
            stream.write(f"image_digest={digest}\nbackup_digest={backup_digest}\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("environment", choices=("test", "prod"))
    parser.add_argument("commit")
    args = parser.parse_args()
    release(args.environment, args.commit)


if __name__ == "__main__":
    main()
