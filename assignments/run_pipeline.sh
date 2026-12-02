#!/bin/bash

# Exit immediately if a command exits with a non-zero status.
set -e

PREFIX="${1:-asplos27-sep}"

PYTHON="${PYTHON:-python3}"
if ! $PYTHON -c "import yaml, ortools" &>/dev/null; then
    if /usr/bin/python3 -c "import yaml, ortools" &>/dev/null; then
        PYTHON="/usr/bin/python3"
    fi
fi

echo "Starting pipeline for conference prefix: ${PREFIX} using ${PYTHON}"

echo
echo "Step 1: Generating topic scores..."
"$PYTHON" generate_topic_scores.py --prefix "${PREFIX}"

echo
echo "Step 2: Rescaling scores..."
"$PYTHON" rescale_scores.py --prefix "${PREFIX}"

echo
echo "Step 3: Combining scores..."
"$PYTHON" combine_scores.py --prefix "${PREFIX}"

echo
echo "Step 4: Analyzing and splitting scores..."
"$PYTHON" analyze_scores.py --prefix "${PREFIX}"

echo
echo "Step 5: Running reviewer assignment..."
"$PYTHON" assign_rr_reviewers.py --prefix "${PREFIX}" --min-relative-score 0.79

echo
echo "Step 6: Analyzing assignments..."
"$PYTHON" analyze_assignments.py --prefix "${PREFIX}"

echo
echo "Step 7: Checking author submission limits..."
"$PYTHON" check_authors.py --prefix "${PREFIX}"

echo
echo "Step 8: Analyzing topics..."
"$PYTHON" analyze_topics.py --prefix "${PREFIX}"

echo "All scripts executed successfully!"
