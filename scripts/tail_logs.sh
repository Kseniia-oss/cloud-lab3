#!/usr/bin/env bash
set -euo pipefail
FN="${1:-processor}"
aws logs tail "/aws/lambda/iot-lab3-${FN//_/-}" --follow --format short --since 2m
