"""Run FinAssist AI on AWS only when it is needed.

uv run --with boto3 --with bcrypt python deploy/aws/manage.py COMMAND

settings  copy the API keys from .env to Parameter Store, encrypted, and make a password
create    create the server (costs money)
status    show the link and whether the server is on
password  show the user name and password for the page
stop      turn the server off
start     turn it on again
update    get the latest version from GitHub and restart
delete    delete everything, including the stored keys
"""

from __future__ import annotations

import secrets
import sys
import time
from pathlib import Path

import bcrypt
import boto3
from dotenv import dotenv_values

HERE = Path(__file__).parent
STACK = "finassist"
APP = "/finassist/app"  # everything here is read by the server
PASSWORD = "/finassist/login-password"  # noqa: S105  the owner's copy; the server gets a hash
USER = "finassist"
REGION = "us-east-1"
KEYS = [
    "OPENAI_API_KEY",
    "OPENAI_MODEL",
    "OPENAI_BASE_URL",
    "OPENAI_REASONING_EFFORT",
    "FRED_API_KEY",
    "ALPHA_VANTAGE_API_KEY",
    "TAVILY_API_KEY",
    "SERPAPI_API_KEY",
]

ssm = boto3.client("ssm", region_name=REGION)
ec2 = boto3.client("ec2", region_name=REGION)
stacks = boto3.client("cloudformation", region_name=REGION)


def outputs() -> dict[str, str]:
    stack = stacks.describe_stacks(StackName=STACK)["Stacks"][0]
    return {o["OutputKey"]: o["OutputValue"] for o in stack.get("Outputs", [])}


def store(name: str, value: str) -> None:
    ssm.put_parameter(Name=name, Value=value, Type="SecureString", Overwrite=True)


def settings() -> None:
    values = dotenv_values(HERE.parents[1] / ".env")
    if not values.get("OPENAI_API_KEY"):
        sys.exit(".env has no OPENAI_API_KEY.")
    for key in KEYS:
        if value := values.get(key):
            if "'" in value or "\n" in value:
                sys.exit(f"{key} has a character that cannot be stored.")
            store(f"{APP}/{key}", value)
            print("stored", key)
    password = secrets.token_urlsafe(15)
    store(PASSWORD, password)
    store(f"{APP}/LOGIN_USER", USER)
    store(f"{APP}/LOGIN_HASH", bcrypt.hashpw(password.encode(), bcrypt.gensalt(12)).decode())
    print("New password made. Show it with: password. A running server also needs: update")


def create() -> None:
    stacks.create_stack(
        StackName=STACK,
        TemplateBody=(HERE / "template.yaml").read_text(encoding="utf-8"),
        Capabilities=["CAPABILITY_IAM"],
        OnFailure="DELETE",
    )
    stacks.get_waiter("stack_create_complete").wait(StackName=STACK)
    status()
    print("The first start builds the app, so the page is not ready at once.")


def status() -> None:
    found = outputs()
    reply = ec2.describe_instances(InstanceIds=[found["ServerId"]])
    print(found["Link"], reply["Reservations"][0]["Instances"][0]["State"]["Name"])


def password() -> None:
    value = ssm.get_parameter(Name=PASSWORD, WithDecryption=True)["Parameter"]["Value"]
    print(f"user: {USER}\npassword: {value}")


def stop() -> None:
    server = outputs()["ServerId"]
    ec2.stop_instances(InstanceIds=[server])
    ec2.get_waiter("instance_stopped").wait(InstanceIds=[server])
    status()


def start() -> None:
    server = outputs()["ServerId"]
    ec2.start_instances(InstanceIds=[server])
    ec2.get_waiter("instance_running").wait(InstanceIds=[server])
    status()


def update() -> None:
    commands = ["git -C /opt/kickstart pull --ff-only", "systemctl restart finassist.service"]
    sent = ssm.send_command(
        InstanceIds=[outputs()["ServerId"]],
        DocumentName="AWS-RunShellScript",
        Parameters={"commands": ["set -e", *commands], "executionTimeout": ["1800"]},
    )["Command"]
    while True:
        time.sleep(10)
        listed = ssm.list_command_invocations(CommandId=sent["CommandId"])["CommandInvocations"]
        if listed and listed[0]["Status"] not in ("Pending", "InProgress", "Delayed"):
            sys.exit(0 if listed[0]["Status"] == "Success" else f"Update: {listed[0]['Status']}")


def delete() -> None:
    if input("Type delete to remove the server and the stored keys: ") != "delete":
        sys.exit("Nothing was deleted.")
    stacks.delete_stack(StackName=STACK)
    stacks.get_waiter("stack_delete_complete").wait(StackName=STACK)
    names = [PASSWORD, *(f"{APP}/{key}" for key in [*KEYS, "LOGIN_USER", "LOGIN_HASH"])]
    for i in range(0, len(names), 10):
        ssm.delete_parameters(Names=names[i : i + 10])
    print("Deleted.")


COMMANDS = {
    f.__name__: f for f in (settings, create, status, password, stop, start, update, delete)
}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[sys.argv[1]]()
