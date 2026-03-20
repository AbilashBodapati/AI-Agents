#!/usr/bin/env python3
"""YouTube Shorts AI Agent — CLI entry point.

Usage:
    python main.py run [--topic TOPIC] [--upload] [--privacy STATUS]
    python main.py fetch
    python main.py script [--topic TOPIC]
"""

import argparse
import json
import logging
import sys

from agent.config import Config
from agent.orchestrator import YouTubeShortsAgent


def setup_logging(verbose: bool = False):
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


def cmd_run(args):
    """Run the full agent pipeline."""
    config = Config().validate()
    agent = YouTubeShortsAgent(config)
    results = agent.run(
        topic=args.topic,
        upload=args.upload,
        privacy_status=args.privacy,
    )
    print("\n" + "=" * 60)
    print("PIPELINE RESULTS")
    print("=" * 60)
    print(json.dumps(results, indent=2, default=str))


def cmd_fetch(args):
    """Fetch and display trending videos."""
    config = Config().validate()
    agent = YouTubeShortsAgent(config)
    videos = agent.fetch_only()

    print(f"\nFound {len(videos)} trending videos/shorts:\n")
    for i, v in enumerate(videos, 1):
        print(f"  {i}. {v.title}")
        print(f"     Channel: {v.channel_title}")
        print(f"     Views: {v.view_count:,} | Likes: {v.like_count:,}")
        print(f"     Short: {'Yes' if v.is_short else 'No'} | Duration: {v.duration}")
        print(f"     URL: {v.url}")
        print()


def cmd_script(args):
    """Generate a script without creating a video."""
    config = Config().validate()
    agent = YouTubeShortsAgent(config)
    script = agent.generate_only(topic=args.topic)

    print("\n" + "=" * 60)
    print(f"GENERATED SCRIPT: {script.title}")
    print("=" * 60)
    print(f"\nHook: {script.hook}")
    print(f"\nScenes ({len(script.scenes)}):")
    for i, scene in enumerate(script.scenes, 1):
        print(f"\n  Scene {i} ({scene['duration_seconds']}s):")
        print(f"    Narration: {scene['narration']}")
        print(f"    Visual: {scene['visual_description']}")
    print(f"\nCTA: {script.call_to_action}")
    print(f"\nFull narration:\n  {script.full_narration}")
    print(f"\nTags: {', '.join(script.tags)}")
    print(f"Est. duration: {script.estimated_duration}s")


def main():
    parser = argparse.ArgumentParser(
        description="YouTube Shorts AI Agent — create trending Shorts automatically"
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging")
    subparsers = parser.add_subparsers(dest="command", help="Command to run")

    # run
    run_parser = subparsers.add_parser("run", help="Full pipeline: fetch → script → video → upload")
    run_parser.add_argument("--topic", type=str, default=None, help="Topic hint for content generation")
    run_parser.add_argument("--upload", action="store_true", help="Upload the generated video to YouTube")
    run_parser.add_argument(
        "--privacy", type=str, default="private",
        choices=["private", "unlisted", "public"],
        help="Privacy status for upload (default: private)",
    )

    # fetch
    subparsers.add_parser("fetch", help="Fetch and display trending videos")

    # script
    script_parser = subparsers.add_parser("script", help="Generate a script only (no video)")
    script_parser.add_argument("--topic", type=str, default=None, help="Topic hint")

    args = parser.parse_args()
    setup_logging(args.verbose)

    if args.command is None:
        parser.print_help()
        sys.exit(1)

    commands = {
        "run": cmd_run,
        "fetch": cmd_fetch,
        "script": cmd_script,
    }
    commands[args.command](args)


if __name__ == "__main__":
    main()
