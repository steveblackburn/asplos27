import argparse
import collections
import csv
import glob
import os

def rescale_file(input_file, output_file, has_header):
    print(f"Rescaling {input_file} to {output_file}...")
    
    # Read data
    entries = []
    try:
        with open(input_file, 'r', newline='', encoding='utf-8') as f:
            if has_header:
                reader = csv.DictReader(f)
                for row in reader:
                    entries.append({'paper': row['paper'], 'reviewer': row['reviewer'], 'score': float(row['score'])})
            else:
                reader = csv.reader(f)
                for row in reader:
                    if len(row) >= 3:
                        entries.append({'paper': row[0], 'reviewer': row[1], 'score': float(row[2])})
    except FileNotFoundError:
        print(f"Error: Input file not found: {input_file}")
        return
                    
    # Sort by score ascending
    entries.sort(key=lambda x: x['score'])
    
    total = len(entries)
    if total == 0:
        print("No entries found.")
        return
        
    print(f"Found {total} entries. Calculating median ranks...")
        
    # Find ties and assign median rank
    score_groups = collections.defaultdict(list)
    for i, entry in enumerate(entries):
        score_groups[entry['score']].append(i)
        
    # Assign scores
    for score, indices in score_groups.items():
        min_pos = indices[0] + 1
        max_pos = indices[-1] + 1
        median_rank = (min_pos + max_pos) / 2.0
        scaled_score = median_rank / total
        
        for i in indices:
            entries[i]['scaled_score'] = scaled_score
            
    # Sort by paper number (numeric) and then by score (descending)
    entries.sort(key=lambda x: (int(x['paper']), -x['scaled_score']))
            
    # Write output
    output_dir = os.path.dirname(output_file)
    if output_dir and not os.path.exists(output_dir):
        os.makedirs(output_dir, exist_ok=True)
        
    with open(output_file, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['paper', 'reviewer', 'score'])
        for entry in entries:
            writer.writerow([entry['paper'], entry['reviewer'], f"{entry['scaled_score']:.6f}"])
            
    print(f"Successfully wrote {output_file}")

def main():
    parser = argparse.ArgumentParser(description="Rescale TPMS and topic scores to median ranks.")
    parser.add_argument("--prefix", default="asplos27-sep", help="Conference prefix (default: asplos27-sep)")
    parser.add_argument("--tpms-file", default=None, help="Input TPMS scores CSV file")
    parser.add_argument("--topic-file", default="data/paper-reviewer-topic-scores.csv", help="Input topic scores CSV file")
    parser.add_argument("--output-tpms", default="data/paper-reviewer-scaled-tpms.csv", help="Output scaled TPMS CSV file")
    parser.add_argument("--output-topic", default="data/paper-reviewer-scaled-topic.csv", help="Output scaled topic CSV file")
    args = parser.parse_args()

    tpms_file = args.tpms_file
    if not tpms_file:
        # Search for matching TPMS file in data/from-tpms/
        candidates = sorted(glob.glob(f"data/from-tpms/{args.prefix}*.csv"))
        if candidates:
            tpms_file = candidates[-1]
        else:
            tpms_file = f"data/from-tpms/{args.prefix}-scores.csv"

    # Check if TPMS file has a header
    has_header_tpms = False
    if os.path.exists(tpms_file):
        try:
            with open(tpms_file, 'r', newline='', encoding='utf-8') as f:
                first_line = f.readline().lower()
                has_header_tpms = first_line.startswith('paper,reviewer') or 'score' in first_line
        except Exception:
            has_header_tpms = False

    # TPMS
    rescale_file(tpms_file, args.output_tpms, has_header=has_header_tpms)
    # Topic
    rescale_file(args.topic_file, args.output_topic, has_header=True)
    print("All done.")

if __name__ == "__main__":
    main()
