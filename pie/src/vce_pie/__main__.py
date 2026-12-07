import argparse
import json
from dataclasses import asdict

from .core import methods


def main():
    parser = argparse.ArgumentParser(description="Inspect the Mathematical Methods curriculum slice")
    parser.add_argument("--skill", help="Show a skill and its prerequisite sequence")
    args = parser.parse_args()
    curriculum = methods()
    try:
        result = (
            {"skill": asdict(curriculum.skill(args.skill)), "path": curriculum.learning_path(args.skill)}
            if args.skill else asdict(curriculum)
        )
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
