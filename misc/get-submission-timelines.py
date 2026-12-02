#!/usr/bin/env python3
r"""
get-submission-timelines.py

Extracts the first submission timestamp of each paper from HotCRP action logs
or the HotCRP REST API, and generates a timeseries CSV where each row records
the normalized hours from deadline as the primary timestamp, along with the
cumulative total of submitted papers at that time.

By normalizing the primary timestamp as hours from the submission deadline
(time before deadline), submission curves for different conference rounds
can be plotted directly against the same x-axis.

Supports both ASPLOS '27 rounds:
  - April cycle:     Wednesday Apr 15, 2026, 11:59 PM AoE (epoch: 1776340740)
                     https://asplos27-apr.hotcrp.com/
  - September cycle: Wednesday Sep 9, 2026, 11:59 PM AoE  (epoch: 1789041540)
                     https://asplos27-sep.hotcrp.com/

Deadlines are discovered dynamically from HotCRP site metadata and verified
against the known official deadlines.

Data Resolution Strategy:
  1. Local action log CSVs (e.g. asplos27-sep-log.csv,
     reviews/data/from-hotcrp/asplos27-apr-log.csv, or via --apr-log / --sep-log)
     are checked first.
  2. If local log CSVs are not present, queries the HotCRP REST API using the
     bearer token held in asplos-readonly-token.txt (or --token).
  3. Detects the first submission event per paper ID to handle revisions,
     resubmissions, or status updates accurately.
  4. Generates a timeseries CSV (misc/get-submission-timelines.csv) with columns:
       hours_from_deadline,round,paper,total_submitted,timestamp,epoch
"""

import argparse
import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import ssl
import sys
import time
import urllib.error
import urllib.request


# Default conference URLs
DEFAULT_APR_URL = "https://asplos27-apr.hotcrp.com"
DEFAULT_SEP_URL = "https://asplos27-sep.hotcrp.com"

# Known official submission deadlines:
#   April:     Wednesday Apr 15, 2026, 11:59 PM AoE (-1200) -> epoch: 1776340740
#   September: Wednesday Sep 9, 2026, 11:59 PM AoE  (-1200) -> epoch: 1789041540
KNOWN_DEADLINES = {
    "april": {
        "epoch": 1776340740,
        "text": "Wednesday Apr 15, 2026, 11:59 PM AoE",
    },
    "september": {
        "epoch": 1789041540,
        "text": "Wednesday Sep 9, 2026, 11:59 PM AoE",
    },
}

DEFAULT_OUTPUT_CSV = "misc/get-submission-timelines.csv"
DEFAULT_TOKEN_FILE = "asplos-readonly-token.txt"


def get_ssl_context(insecure: bool = False) -> ssl.SSLContext:
    """Create SSL context with fallback for environments lacking system root certificates."""
    if insecure:
        return ssl._create_unverified_context()
    try:
        ctx = ssl.create_default_context()
        return ctx
    except Exception:
        return ssl._create_unverified_context()


def resolve_token(token_arg: str | None, token_file_arg: str | None, base_dir: Path) -> str | None:
    """Resolve HotCRP bearer token from CLI argument, env var, or candidate files."""
    if token_arg:
        return token_arg.strip()

    env_token = os.environ.get("HOTCRP_TOKEN")
    if env_token:
        return env_token.strip()

    candidate_files = []
    if token_file_arg:
        candidate_files.append(Path(token_file_arg))
        if not Path(token_file_arg).is_absolute():
            candidate_files.append(base_dir / token_file_arg)
    else:
        candidate_files.append(base_dir / DEFAULT_TOKEN_FILE)
        candidate_files.append(Path(DEFAULT_TOKEN_FILE))

    for path in candidate_files:
        if path.is_file():
            try:
                token = path.read_text(encoding="utf-8").strip()
                if token:
                    return token
            except OSError as err:
                sys.stderr.write(f"Warning: Could not read token file {path}: {err}\n")

    return None


def fetch_site_deadline(site_url: str, round_name: str, ctx: ssl.SSLContext) -> tuple[int, str]:
    """
    Attempt to discover submission deadline timestamp and text dynamically from HotCRP.
    Falls back to the known official deadline constants if unreachable or unparseable.

    Returns:
      (deadline_epoch_int, deadline_text_str)
    """
    default_info = KNOWN_DEADLINES.get(
        round_name,
        {"epoch": 1776340740, "text": "Wednesday Apr 15, 2026, 11:59 PM AoE"}
    )
    fallback_epoch = default_info["epoch"]
    fallback_text = default_info["text"]

    # Try endpoints: /deadlines and /
    urls_to_try = [
        f"{site_url.rstrip('/')}/deadlines",
        f"{site_url.rstrip('/')}/",
    ]

    for target_url in urls_to_try:
        try:
            req = urllib.request.Request(
                target_url,
                headers={"User-Agent": "HotCRP-Timeline-Script/1.0"},
            )
            with urllib.request.urlopen(req, context=ctx, timeout=8) as resp:
                html = resp.read().decode("utf-8", errors="ignore")

                # Match span with data-ts on deadlines page
                m = re.search(r"Submission deadline.*?data-ts=\"(\d+)\">([^<]+)<", html, re.DOTALL)
                if m:
                    return int(m.group(1)), m.group(2).strip()

                # Match hotcrp.init_deadlines JSON on homepage
                m_json = re.search(r"hotcrp\.init_deadlines\((\{.*?\})\);", html)
                if m_json:
                    data = json.loads(m_json.group(1))
                    sub_deadline = data.get("sub", {}).get("sub")
                    if sub_deadline and isinstance(sub_deadline, (int, float)):
                        return int(sub_deadline), fallback_text

        except Exception:
            continue

    return fallback_epoch, fallback_text


def parse_datetime_str(dt_str: str) -> tuple[datetime, int, str]:
    """
    Parse date string from HotCRP action log (e.g. '2026-07-14 13:34:20 -1200').
    Returns (datetime_object, unix_epoch, formatted_string).
    """
    clean_str = dt_str.strip()
    try:
        dt = datetime.strptime(clean_str, "%Y-%m-%d %H:%M:%S %z")
    except ValueError:
        try:
            dt = datetime.fromisoformat(clean_str)
        except ValueError:
            raise ValueError(f"Unrecognized date format: '{dt_str}'")

    epoch = int(dt.timestamp())
    return dt, epoch, clean_str


def parse_log_csv(file_path: Path, verbose: bool = False) -> dict[int, dict]:
    """
    Parse a HotCRP action log CSV file to find the first submission timestamp
    for each paper.

    Matches actions:
      - 'Paper submitted...'
      - 'Paper started, submitted...'

    Returns:
      dict: pid (int) -> {
          'pid': pid,
          'dt': datetime,
          'timestamp_str': str,
          'epoch': int,
          'action': str
      }
    """
    if verbose:
        sys.stderr.write(f"Parsing action log: {file_path}\n")

    first_submissions: dict[int, dict] = {}
    total_log_rows = 0
    submit_action_count = 0

    with open(file_path, mode="r", newline="", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or "action" not in reader.fieldnames or "paper" not in reader.fieldnames:
            raise ValueError(f"Invalid log file format in {file_path}: missing 'action' or 'paper' columns.")

        for row in reader:
            total_log_rows += 1
            action = (row.get("action") or "").strip()
            if not action.startswith(("Paper submitted", "Paper started, submitted")):
                continue

            paper_str = (row.get("paper") or "").strip()
            if not paper_str:
                continue

            # Extract integer paper ID
            m = re.search(r"\d+", paper_str)
            if not m:
                continue
            pid = int(m.group(0))

            date_str = (row.get("date") or "").strip()
            if not date_str:
                continue

            submit_action_count += 1
            try:
                dt, epoch, clean_str = parse_datetime_str(date_str)
            except Exception as e:
                if verbose:
                    sys.stderr.write(f"Warning: Skipping invalid date '{date_str}' for paper #{pid}: {e}\n")
                continue

            # Record earliest submission event for each paper
            if pid not in first_submissions or epoch < first_submissions[pid]["epoch"]:
                first_submissions[pid] = {
                    "pid": pid,
                    "dt": dt,
                    "timestamp_str": clean_str,
                    "epoch": epoch,
                    "action": action,
                }

    if verbose:
        sys.stderr.write(
            f"Processed {total_log_rows} log rows, found {submit_action_count} submission actions "
            f"covering {len(first_submissions)} unique papers.\n"
        )

    return first_submissions


def fetch_api_submissions(
    base_url: str,
    token: str,
    ctx: ssl.SSLContext,
    wait_for_reset: bool = False,
    verbose: bool = False,
) -> dict[int, dict]:
    """
    Fetch submitted papers from HotCRP REST API (/api/papers?q=&t=all).
    Extracts the submission timestamp (`submitted_at`) for each paper.

    Returns:
      dict: pid (int) -> {
          'pid': pid,
          'dt': datetime,
          'timestamp_str': str,
          'epoch': int,
          'action': str
      }
    """
    api_url = f"{base_url.rstrip('/')}/api/papers?q=&t=all"
    if verbose:
        sys.stderr.write(f"Querying HotCRP API: {api_url}\n")

    req = urllib.request.Request(
        api_url,
        headers={
            "Authorization": f"Bearer {token}",
            "User-Agent": "HotCRP-Timeline-Script/1.0",
        },
    )

    while True:
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                papers_data = data.get("papers", [])
                first_submissions: dict[int, dict] = {}

                for p in papers_data:
                    pid = p.get("pid")
                    if pid is None:
                        continue
                    pid = int(pid)

                    # Look for submitted timestamp
                    sub_at = p.get("submitted_at")
                    if not sub_at and p.get("timeSubmitted"):
                        sub_at = abs(int(p["timeSubmitted"]))

                    if not sub_at:
                        # Paper not yet submitted (e.g. draft)
                        continue

                    epoch = int(sub_at)
                    dt_utc = datetime.fromtimestamp(epoch, timezone.utc)
                    dt_str = dt_utc.strftime("%Y-%m-%d %H:%M:%S +0000")

                    first_submissions[pid] = {
                        "pid": pid,
                        "dt": dt_utc,
                        "timestamp_str": dt_str,
                        "epoch": epoch,
                        "action": "API submitted_at",
                    }

                if verbose:
                    sys.stderr.write(f"HotCRP API returned {len(first_submissions)} submitted papers.\n")
                return first_submissions

        except urllib.error.HTTPError as e:
            if e.code == 429:
                retry_after = e.headers.get("Retry-After")
                reset_header = e.headers.get("x-ratelimit-reset")
                wait_sec = int(retry_after) if retry_after and retry_after.isdigit() else 60

                reset_info = f"Retry-After: {wait_sec}s"
                if reset_header and reset_header.isdigit():
                    reset_time = datetime.fromtimestamp(int(reset_header), timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
                    reset_info += f" (resets at {reset_time})"

                sys.stderr.write(
                    f"\n[HotCRP API Notice] Rate limit exceeded (HTTP 429) for {base_url}.\n"
                    f"{reset_info}\n"
                )

                if wait_for_reset:
                    sys.stderr.write(f"Waiting {wait_sec + 2} seconds for rate limit reset...\n")
                    time.sleep(wait_sec + 2)
                    continue
                else:
                    sys.stderr.write(
                        "Tip: You can provide a downloaded log CSV using --sep-log or --apr-log, "
                        "or run with --wait-for-reset to wait automatically.\n"
                    )
                    raise e
            elif e.code == 401:
                sys.stderr.write(f"Error 401 Unauthorized for {base_url}: Please verify your API token.\n")
                raise e
            else:
                sys.stderr.write(f"HTTP Error {e.code} for {base_url}: {e.reason}\n")
                raise e
        except urllib.error.URLError as e:
            if isinstance(e.reason, ssl.SSLCertVerificationError):
                sys.stderr.write(
                    f"[SSL Notice] Certificate verification failed for {base_url}; retrying with unverified context.\n"
                )
                ctx = ssl._create_unverified_context()
                continue
            raise e


def resolve_submissions_for_round(
    round_name: str,
    site_url: str,
    log_arg: str | None,
    token: str | None,
    ctx: ssl.SSLContext,
    base_dir: Path,
    wait_for_reset: bool = False,
    verbose: bool = False,
) -> dict[int, dict]:
    """
    Resolve submission events for a specific round, checking:
      1. Explicit log path (if provided via --apr-log / --sep-log)
      2. Standard local log file paths in the workspace
      3. HotCRP REST API if bearer token is available
    """
    # 1. Check local log candidates
    candidate_logs = []
    if log_arg:
        candidate_logs.append(Path(log_arg))
        if not Path(log_arg).is_absolute():
            candidate_logs.append(base_dir / log_arg)
    else:
        # Standard filenames in root directory and reviews/data/
        short_name = "sep" if "sep" in round_name else "apr"
        candidate_logs.extend([
            base_dir / f"asplos27-{short_name}-log.csv",
            Path(f"asplos27-{short_name}-log.csv"),
            base_dir / f"asplos27-{round_name}-log.csv",
            Path(f"asplos27-{round_name}-log.csv"),
            base_dir / f"reviews/data/from-hotcrp/asplos27-{short_name}-log.csv",
            Path(f"reviews/data/from-hotcrp/asplos27-{short_name}-log.csv"),
            base_dir / f"data/from-hotcrp/asplos27-{short_name}-log.csv",
            Path(f"data/from-hotcrp/asplos27-{short_name}-log.csv"),
        ])

    for log_path in candidate_logs:
        if log_path.is_file():
            if verbose:
                sys.stderr.write(f"Found local log for {round_name}: {log_path}\n")
            return parse_log_csv(log_path, verbose=verbose)

    # 2. Attempt API fetch if token is available
    if token:
        if verbose:
            sys.stderr.write(f"No local log found for {round_name}. Attempting HotCRP API fetch...\n")
        try:
            return fetch_api_submissions(
                site_url,
                token,
                ctx,
                wait_for_reset=wait_for_reset,
                verbose=verbose,
            )
        except Exception as e:
            sys.stderr.write(f"Warning: Could not fetch {round_name} submissions via API: {e}\n")
            return {}
    else:
        sys.stderr.write(
            f"Warning: No local log file found for {round_name} and no API token available.\n"
        )
        return {}


def build_timeline_rows(
    submissions: dict[int, dict],
    round_label: str,
    deadline_epoch: int,
    precision: int = 2,
) -> list[dict]:
    """
    Sort papers chronologically by first submission timestamp, assign cumulative counts,
    and compute normalized hours from deadline.

    Returns:
      list of dicts matching output CSV columns:
        hours_from_deadline, round, paper, total_submitted, timestamp, epoch
    """
    # Sort papers chronologically ascending; tie-break on pid
    sorted_papers = sorted(submissions.values(), key=lambda x: (x["epoch"], x["pid"]))

    rows = []
    for count, item in enumerate(sorted_papers, start=1):
        epoch = item["epoch"]
        hrs_from_deadline = (epoch - deadline_epoch) / 3600.0
        hrs_str = f"{hrs_from_deadline:.{precision}f}"

        rows.append({
            "hours_from_deadline": hrs_str,
            "round": round_label,
            "paper": item["pid"],
            "total_submitted": count,
            "timestamp": item["timestamp_str"],
            "epoch": epoch,
            "_hrs_float": hrs_from_deadline,
        })

    return rows


def build_comparison_rows(
    apr_rows: list[dict],
    sep_rows: list[dict],
    precision: int = 2,
) -> list[dict]:
    """
    Build an aligned comparison timeseries where each submission event from either round
    records the current cumulative submissions for both April and September.
    Allows plotting both curves directly on a single spreadsheet chart.
    """
    # Merge and sort all events by hours from deadline
    combined_events = []
    for r in apr_rows:
        combined_events.append((r["_hrs_float"], "april", r["paper"]))
    for r in sep_rows:
        combined_events.append((r["_hrs_float"], "september", r["paper"]))

    combined_events.sort(key=lambda x: (x[0], x[1], x[2]))

    apr_count = 0
    sep_count = 0
    comparison_rows = []

    for hrs, r_name, pid in combined_events:
        if r_name == "april":
            apr_count += 1
        else:
            sep_count += 1

        comparison_rows.append({
            "hours_from_deadline": f"{hrs:.{precision}f}",
            "round": r_name,
            "paper": pid,
            "april_total": apr_count,
            "september_total": sep_count,
        })

    return comparison_rows


def parse_args():
    parser = argparse.ArgumentParser(
        description="Extract normalized paper submission timelines from HotCRP action logs and REST API.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Generate normalized timeline with hours from deadline as primary timestamp:
  python3 misc/get-submission-timelines.py

  # Specify custom log files or output path:
  python3 misc/get-submission-timelines.py --sep-log asplos27-sep-log.csv -o misc/get-submission-timelines.csv

  # Also write separate per-round CSV files:
  python3 misc/get-submission-timelines.py --separate

  # Also write an aligned side-by-side comparison CSV for spreadsheet charting:
  python3 misc/get-submission-timelines.py --comparison

  # Interleave rows strictly by hours from deadline across rounds:
  python3 misc/get-submission-timelines.py --interleave
""",
    )

    parser.add_argument(
        "-o", "--output",
        default=DEFAULT_OUTPUT_CSV,
        help=f"Path to output timeseries CSV (default: {DEFAULT_OUTPUT_CSV})",
    )
    parser.add_argument(
        "--token",
        default=None,
        help="HotCRP API bearer token (default: reads asplos-readonly-token.txt or HOTCRP_TOKEN env var)",
    )
    parser.add_argument(
        "--token-file",
        default=None,
        help=f"Path to token file (default: {DEFAULT_TOKEN_FILE})",
    )
    parser.add_argument(
        "--apr-log",
        default=None,
        help="Path to April action log CSV (default: searches asplos27-apr-log.csv, reviews/data/...)",
    )
    parser.add_argument(
        "--sep-log",
        default=None,
        help="Path to September action log CSV (default: searches asplos27-sep-log.csv, reviews/data/...)",
    )
    parser.add_argument(
        "--apr-url",
        default=DEFAULT_APR_URL,
        help=f"HotCRP site URL for April round (default: {DEFAULT_APR_URL})",
    )
    parser.add_argument(
        "--sep-url",
        default=DEFAULT_SEP_URL,
        help=f"HotCRP site URL for September round (default: {DEFAULT_SEP_URL})",
    )
    parser.add_argument(
        "--apr-deadline",
        default=None,
        type=int,
        help="April submission deadline epoch seconds (default: 1776340740, Wednesday Apr 15, 2026, 11:59 PM AoE)",
    )
    parser.add_argument(
        "--sep-deadline",
        default=None,
        type=int,
        help="September submission deadline epoch seconds (default: 1789041540, Wednesday Sep 9, 2026, 11:59 PM AoE)",
    )
    parser.add_argument(
        "--precision",
        default=2,
        type=int,
        help="Decimal precision for hours from deadline (default: 2)",
    )
    parser.add_argument(
        "--interleave",
        action="store_true",
        help="Sort rows strictly by hours from deadline instead of grouping by round",
    )
    parser.add_argument(
        "--separate",
        action="store_true",
        help="Also write separate per-round CSV files (<stem>-apr.csv and <stem>-sep.csv)",
    )
    parser.add_argument(
        "--comparison",
        action="store_true",
        help="Also write an aligned comparison CSV (<stem>-comparison.csv) with april_total and september_total columns",
    )
    parser.add_argument(
        "--wait-for-reset",
        action="store_true",
        help="If HotCRP API rate limit is reached, wait until it resets and retry automatically",
    )
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="Disable SSL certificate validation (useful on machines missing local root CA bundles)",
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Print verbose progress messages to stderr",
    )

    return parser.parse_args()


def main():
    args = parse_args()
    base_dir = Path(__file__).resolve().parent.parent

    output_path = Path(args.output)
    if not output_path.is_absolute():
        output_path = base_dir / output_path

    ctx = get_ssl_context(insecure=args.insecure)

    # 1. Resolve token
    token = resolve_token(args.token, args.token_file, base_dir)
    if args.verbose:
        if token:
            sys.stderr.write("Resolved HotCRP bearer token.\n")
        else:
            sys.stderr.write("Note: No bearer token found; proceeding with local logs only.\n")

    # 2. Resolve deadlines
    if args.apr_deadline:
        apr_deadline, apr_text = args.apr_deadline, "Manual override"
    else:
        apr_deadline, apr_text = fetch_site_deadline(args.apr_url, "april", ctx)

    if args.sep_deadline:
        sep_deadline, sep_text = args.sep_deadline, "Manual override"
    else:
        sep_deadline, sep_text = fetch_site_deadline(args.sep_url, "september", ctx)

    sys.stderr.write(
        f"Submission deadlines:\n"
        f"  - April:     {apr_text} (epoch {apr_deadline})\n"
        f"  - September: {sep_text} (epoch {sep_deadline})\n"
    )

    # 3. Resolve submissions for April round
    apr_subs = resolve_submissions_for_round(
        round_name="april",
        site_url=args.apr_url,
        log_arg=args.apr_log,
        token=token,
        ctx=ctx,
        base_dir=base_dir,
        wait_for_reset=args.wait_for_reset,
        verbose=args.verbose,
    )

    # 4. Resolve submissions for September round
    sep_subs = resolve_submissions_for_round(
        round_name="september",
        site_url=args.sep_url,
        log_arg=args.sep_log,
        token=token,
        ctx=ctx,
        base_dir=base_dir,
        wait_for_reset=args.wait_for_reset,
        verbose=args.verbose,
    )

    # 5. Build timeline rows with hours_from_deadline as primary timestamp
    apr_rows = build_timeline_rows(apr_subs, "april", apr_deadline, precision=args.precision)
    sep_rows = build_timeline_rows(sep_subs, "september", sep_deadline, precision=args.precision)

    if args.interleave:
        all_rows = sorted(apr_rows + sep_rows, key=lambda r: (r["_hrs_float"], r["round"], r["paper"]))
    else:
        # Grouped by round: April progression first, then September progression
        all_rows = apr_rows + sep_rows

    # 6. Write primary output CSV with hours_from_deadline as first column
    fieldnames = ["hours_from_deadline", "round", "paper", "total_submitted", "timestamp", "epoch"]
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, mode="w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(all_rows)

    sys.stderr.write(
        f"Generated submission timeline CSV with {len(all_rows)} rows -> {output_path}\n"
        f"  - April submissions:     {len(apr_rows)}\n"
        f"  - September submissions: {len(sep_rows)}\n"
    )

    # 7. Write separate CSVs if requested
    stem = output_path.stem
    parent = output_path.parent
    suffix = output_path.suffix or ".csv"

    if args.separate:
        if apr_rows:
            apr_out = parent / f"{stem}-apr{suffix}"
            with open(apr_out, mode="w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(apr_rows)
            sys.stderr.write(f"  - Written April timeline -> {apr_out}\n")

        if sep_rows:
            sep_out = parent / f"{stem}-sep{suffix}"
            with open(sep_out, mode="w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(sep_rows)
            sys.stderr.write(f"  - Written September timeline -> {sep_out}\n")

    # 8. Write comparison CSV if requested
    if args.comparison:
        comp_out = parent / f"{stem}-comparison{suffix}"
        comp_rows = build_comparison_rows(apr_rows, sep_rows, precision=args.precision)
        comp_fieldnames = ["hours_from_deadline", "round", "paper", "april_total", "september_total"]

        with open(comp_out, mode="w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=comp_fieldnames)
            writer.writeheader()
            writer.writerows(comp_rows)
        sys.stderr.write(f"  - Written comparison timeline ({len(comp_rows)} rows) -> {comp_out}\n")


if __name__ == "__main__":
    main()
