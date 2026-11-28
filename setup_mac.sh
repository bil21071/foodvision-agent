#!/bin/bash
# FoodVision-Agent: one-time setup on macOS (Phase 1 of the build guide).
# Run it from Terminal:   bash ~/Desktop/foodvision/setup_mac.sh
# It is safe to run again: every step is skipped if it is already done.
#
#   bash setup_mac.sh              environment + Ollama models + git + health check
#   bash setup_mac.sh --no-models  skip the two Ollama downloads (about 9.6 GB together)

cd "$(dirname "$0")" || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.homebrew/bin:$PATH"
PULL_MODELS=1; [ "$1" = "--no-models" ] && PULL_MODELS=0
say() { printf "\n\033[1m== %s\033[0m\n" "$1"; }

# ---- 1. Python (3.11 as in the guide; 3.10 to 3.13 also work)
say "1/5 Python"
PY=""
for c in python3.11 python3.12 python3.13 python3.10 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,13) else 1)' 2>/dev/null; then
    PY="$c"; break
  fi
done
if [ -z "$PY" ] && command -v brew >/dev/null 2>&1; then
  echo "No suitable Python found; installing Python 3.11 with Homebrew..."
  brew install python@3.11 && PY="$(brew --prefix)/bin/python3.11"
fi
if [ -z "$PY" ]; then
  echo "Python 3.10-3.13 was not found. Install Python 3.11 from https://www.python.org/downloads/ and run this script again."
  exit 1
fi
echo "Using $PY ($($PY --version))"

# ---- 2. Virtual environment and libraries
say "2/5 Virtual environment and libraries (a few minutes the first time)"
[ -d .venv ] || "$PY" -m venv .venv || exit 1
# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install --quiet --upgrade pip
if ! python -m pip install -r requirements.txt; then
  echo "pip install failed. Read the error above, fix it, and run this script again."; exit 1
fi
echo "Libraries installed."

# ---- 3. Ollama and the two local models
say "3/5 Ollama"
LLM_OK=1
if ! command -v ollama >/dev/null 2>&1 && [ -x /Applications/Ollama.app/Contents/Resources/ollama ]; then
  export PATH="/Applications/Ollama.app/Contents/Resources:$PATH"
fi
if ! command -v ollama >/dev/null 2>&1; then
  echo "Ollama is not installed. Download it from https://ollama.com/download, open it once, then run this script again."
  LLM_OK=0
else
  if ! ollama list >/dev/null 2>&1; then
    echo "Starting Ollama..."
    open -a Ollama 2>/dev/null || (nohup ollama serve >/dev/null 2>&1 &)
    for _ in $(seq 1 20); do ollama list >/dev/null 2>&1 && break; sleep 1; done
  fi
  if ! ollama list >/dev/null 2>&1; then
    echo "Ollama did not start. Open the Ollama app by hand and run this script again."; LLM_OK=0
  else
    for m in llama3.1:8b llava:7b; do
      if ollama list | awk '{print $1}' | grep -qx "$m"; then
        echo "$m is already downloaded."
      elif [ "$PULL_MODELS" = 1 ]; then
        echo "Downloading $m (about 4.7-4.9 GB)..."; ollama pull "$m" || LLM_OK=0
      else
        echo "$m is missing (skipped because of --no-models). Later: ollama pull $m"
        [ "$m" = "llama3.1:8b" ] && LLM_OK=0
      fi
    done
  fi
fi

# ---- 4. Git: first commit, so you can always return to a working version
say "4/5 Git"
if ! command -v git >/dev/null 2>&1; then
  echo "Git is not installed (run: xcode-select --install). Skipping."
elif [ -d .git ]; then
  echo "Already a git repository."
else
  git init -q && git add . && git commit -q -m "start" && echo "Created the repository and the first commit ('start')." \
    || echo "git commit failed. Set your name and email (git config --global user.name / user.email), then: git add . && git commit -m start"
fi

# ---- 5. Health check
say "5/5 Health check"
if [ "$LLM_OK" = 1 ]; then python check_setup.py; else python check_setup.py --no-llm; fi
STATUS=$?

say "Finished"
echo "Start the app with:"
echo "    cd \"$(pwd)\" && source .venv/bin/activate && streamlit run app.py"
exit $STATUS
