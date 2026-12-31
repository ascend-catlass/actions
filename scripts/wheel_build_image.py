"""Resolve and check the dated local Docker image used to build DSL wheels."""
import argparse
import json
import os
import re
from datetime import datetime, timedelta, timezone

IMAGE_REPOSITORY = "catlass-python-wheelbuild"
ARCHES = {"x86_64": "X64", "aarch64": "ARM64"}
# Asia/Shanghai has used UTC+08:00 without daylight saving time since 1991.
SHANGHAI = timezone(timedelta(hours=8))


def validate_image_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{8}", value):
        raise ValueError("image_date must be an 8-digit YYYYMMDD date")
    try:
        datetime.strptime(value, "%Y%m%d")
    except ValueError as error:
        raise ValueError(f"image_date is not a valid calendar date: {value}") from error
    return value


def resolve_image_date(value, now=None):
    value = "" if value is None else value
    if value:
        return validate_image_date(value)
    if now is None:
        now = datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(SHANGHAI).strftime("%Y%m%d")


def image_reference(image_date):
    date = validate_image_date(image_date)
    return f"{IMAGE_REPOSITORY}:{date}"


def check_matrix(image_date, target_arch):
    date = validate_image_date(image_date)
    if target_arch and target_arch not in ARCHES:
        raise ValueError("target_arch must be x86_64, aarch64, or empty for both")
    arches = [target_arch] if target_arch else list(ARCHES)
    return {
        "image_date": date,
        "image": image_reference(date),
        "check_matrix": json.dumps({"include": [
            {"target_arch": arch, "runner_arch": ARCHES[arch]} for arch in arches
        ]}),
    }


def date_outputs(value):
    return {"image_date": resolve_image_date(value)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["date", "select"])
    args = parser.parse_args()
    env = os.environ
    try:
        if args.mode == "date":
            result = date_outputs(env.get("IMAGE_DATE", ""))
        else:
            image_date = env.get("IMAGE_DATE", "")
            if not image_date:
                raise ValueError("image_date is required when selecting a wheel image")
            result = check_matrix(image_date, env.get("TARGET_ARCH", ""))
        with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            for key, value in result.items():
                output.write(f"{key}={value}\n")
    except (ValueError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
