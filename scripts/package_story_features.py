"""Build the shared AWS Lambda ZIP from the two story feature handlers."""

import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
MODULES = ('backend/daily_story.py', 'backend/story_features.py', 'backend/account_stories.py',
           'backend/delivery_tracking.py')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='Path for a new ZIP file')
    args = parser.parse_args()
    with ZipFile(args.output, 'x', ZIP_DEFLATED) as archive:
        for name in MODULES:
            archive.write(ROOT / name, name)
    print(args.output.resolve())


if __name__ == '__main__':
    main()
