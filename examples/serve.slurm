#!/usr/bin/env bash
#SBATCH --job-name=signcorra
#SBATCH --cpus-per-task=4
#SBATCH --mem=8G
#SBATCH --time=24:00:00
# Adapt account, partition, software and log paths to your site.
set -euo pipefail
: "${SIGNCORRA_APP:?Set to the app directory}"
: "${SIGNCORRA_CONFIG:?Set to the private config.json}"
cd "$SIGNCORRA_APP"
python3 -u remote.py --config "$SIGNCORRA_CONFIG"
