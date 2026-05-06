#!/bin/bash

# Ralph - Autonomous AI Agent Loop for Cephly Production Deployment
# Based on: https://github.com/snarktank/ralph
#
# This script runs Claude Code repeatedly until all PRD items are complete.
# Each iteration is a fresh instance with clean context.
# Memory persists via git history, progress.txt, and prd.json.

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Configuration
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PRD_FILE="$REPO_ROOT/prd.json"
PROGRESS_FILE="$REPO_ROOT/progress.txt"
CLAUDE_PROMPT_FILE="$REPO_ROOT/CLAUDE.md"
ITERATION_COUNT=0
MAX_ITERATIONS=100

# Check prerequisites
check_prerequisites() {
    echo -e "${BLUE}Checking prerequisites...${NC}"

    if ! command -v claude &> /dev/null; then
        echo -e "${RED}Error: Claude Code CLI not found${NC}"
        echo "Install with: npm install -g @anthropic-ai/claude-code"
        exit 1
    fi

    if ! command -v jq &> /dev/null; then
        echo -e "${RED}Error: jq not found${NC}"
        echo "Install with: brew install jq (macOS) or apt-get install jq (Linux)"
        exit 1
    fi

    if [ ! -f "$PRD_FILE" ]; then
        echo -e "${RED}Error: prd.json not found at $PRD_FILE${NC}"
        exit 1
    fi

    if [ ! -f "$PROGRESS_FILE" ]; then
        echo -e "${YELLOW}Warning: progress.txt not found, will create${NC}"
    fi

    # Check if we're in a git repo
    if ! git rev-parse --git-dir > /dev/null 2>&1; then
        echo -e "${RED}Error: Not in a git repository${NC}"
        exit 1
    fi

    echo -e "${GREEN}✓ Prerequisites check passed${NC}"
}

# Get next pending item from prd.json
get_next_item() {
    local item
    item=$(jq -r '.items[] | select(.status == "pending") | select(.priority == "critical") | .id' "$PRD_FILE" | head -1)

    if [ -z "$item" ]; then
        item=$(jq -r '.items[] | select(.status == "pending") | select(.priority == "high") | .id' "$PRD_FILE" | head -1)
    fi

    if [ -z "$item" ]; then
        item=$(jq -r '.items[] | select(.status == "pending") | select(.priority == "medium") | .id' "$PRD_FILE" | head -1)
    fi

    if [ -z "$item" ]; then
        item=$(jq -r '.items[] | select(.status == "pending") | .id' "$PRD_FILE" | head -1)
    fi

    echo "$item"
}

# Get item details
get_item_title() {
    jq -r ".items[] | select(.id == \"$1\") | .title" "$PRD_FILE"
}

get_item_description() {
    jq -r ".items[] | select(.id == \"$1\") | .description" "$PRD_FILE"
}

get_item_priority() {
    jq -r ".items[] | select(.id == \"$1\") | .priority" "$PRD_FILE"
}

# Count remaining items
count_remaining() {
    jq '[.items[] | select(.status == "pending" or .status == "in_progress")] | length' "$PRD_FILE"
}

count_completed() {
    jq '[.items[] | select(.status == "completed")] | length' "$PRD_FILE"
}

count_total() {
    jq '.items | length' "$PRD_FILE"
}

# Build Claude prompt
build_claude_prompt() {
    local item_id="$1"
    local item_title
    local item_description
    local item_priority

    item_title=$(get_item_title "$item_id")
    item_description=$(get_item_description "$item_id")
    item_priority=$(get_item_priority "$item_id")

    cat << EOF
You are working on the Cephly Multi-Agents Production Deployment using Ralph.

CURRENT ITEM TO COMPLETE:
- ID: $item_id
- Title: $item_title
- Priority: $item_priority
- Description: $item_description

INSTRUCTIONS:
1. Read prd.json to get full details about item $item_id
2. Read the existing codebase to understand current state
3. Implement the item according to the acceptance criteria in prd.json
4. Create or modify all files listed for this item
5. Test your changes (run tests, verify compilation, etc.)
6. Update progress.txt to mark item $item_id as completed
7. Update prd.json to set status to "completed" for item $item_id
8. Git commit with message: "[$item_id] $item_title"
9. Report what was completed and any issues encountered

ACCEPTANCE CRITERIA:
Check prd.json for the specific acceptance criteria for this item.

IMPORTANT:
- Do not commit secrets or credentials
- Ensure all tests pass before marking complete
- If you get stuck, commit partial progress and explain the blocker
- Update both progress.txt and prd.json

Start by reading prd.json and progress.txt, then begin implementation.
EOF
}

# Run single iteration
run_iteration() {
    ITERATION_COUNT=$((ITERATION_COUNT + 1))

    local total
    local completed
    local remaining
    local next_item

    total=$(count_total)
    completed=$(count_completed)
    remaining=$(count_remaining)
    next_item=$(get_next_item)

    echo -e "${BLUE}========================================${NC}"
    echo -e "${BLUE}Ralph Iteration $ITERATION_COUNT${NC}"
    echo -e "${BLUE}========================================${NC}"
    echo -e "Progress: ${GREEN}$completed${NC}/${YELLOW}$total${NC} items complete (${BLUE}$remaining${NC} remaining)"
    echo ""

    if [ -z "$next_item" ]; then
        echo -e "${GREEN}🎉 All items complete! Production deployment PRD is done.${NC}"
        return 0
    fi

    if [ "$ITERATION_COUNT" -gt "$MAX_ITERATIONS" ]; then
        echo -e "${RED}⚠️  Reached max iterations ($MAX_ITERATIONS). Stopping.${NC}"
        echo -e "${YELLOW}Run again to continue.${NC}"
        return 1
    fi

    local item_title
    local item_priority
    item_title=$(get_item_title "$next_item")
    item_priority=$(get_item_priority "$next_item")

    echo -e "Next item: ${YELLOW}$next_item${NC} - $item_title (${RED}$item_priority${NC})"
    echo ""

    # Build and run Claude prompt
    local prompt
    prompt=$(build_claude_prompt "$next_item")

    echo -e "${BLUE}Starting Claude Code...${NC}"
    echo ""

    # Run Claude with the prompt
    echo "$prompt" | claude --print

    # Check if there were changes
    if git diff --quiet && git diff --cached --quiet; then
        echo -e "${YELLOW}⚠️  No changes detected in iteration $ITERATION_COUNT${NC}"
        echo -e "${YELLOW}You may need to manually run Claude and check for issues.${NC}"
    else
        echo -e "${GREEN}✓ Changes detected${NC}"
    fi

    return 0
}

# Main loop
main() {
    echo -e "${GREEN}"
    cat << "EOF"
    ____
   / __ \___  _______  ______ _      ______ ___  ___  ____
  / /_/ / _ \/ ___/ / / / __ \ | /| / / __ `__ \/ _ \/ __ \
 / _, _/  __/ /  / /_/ / /_/ / |/ |/ / / / / / /  __/ / / /
/_/ |_|\___/_/   \__, /\____/|__/|__/_/ /_/ /_/\___/_/ /_/
                /____/

EOF
    echo -e "${NC}"

    echo "Autonomous AI Agent Loop for Production Deployment"
    echo "Based on: https://github.com/snarktank/ralph"
    echo ""

    # Check prerequisites
    check_prerequisites

    echo ""
    echo -e "${BLUE}Starting Ralph loop...${NC}"
    echo "Press Ctrl+C to stop at any time"
    echo ""

    # Run iterations until complete
    while true; do
        if ! run_iteration; then
            break
        fi

        local remaining
        remaining=$(count_remaining)

        if [ "$remaining" -eq 0 ]; then
            echo ""
            echo -e "${GREEN}========================================${NC}"
            echo -e "${GREEN}🎉 RALPH COMPLETE!${NC}"
            echo -e "${GREEN}========================================${NC}"
            echo ""
            echo -e "${GREEN}All 47 PRD items have been completed!${NC}"
            echo -e "${GREEN}Cephly Multi-Agents is ready for production!${NC}"
            echo ""
            echo "Next steps:"
            echo "1. Review all changes in git history"
            echo "2. Run final integration tests"
            echo "3. Deploy to staging for validation"
            echo "4. Deploy to production"
            echo ""
            break
        fi

        echo ""
        echo -e "${BLUE}--- Waiting 5 seconds before next iteration ---${NC}"
        echo ""
        sleep 5
    done
}

# Handle arguments
case "${1:-}" in
    --status|-s)
        total=$(count_total)
        completed=$(count_completed)
        remaining=$(count_remaining)
        percent=$((completed * 100 / total))

        echo "Ralph Status for Cephly Production Deployment"
        echo "============================================"
        echo "Total items: $total"
        echo "Completed: $completed"
        echo "Remaining: $remaining"
        echo "Progress: $percent%"
        echo ""

        echo "Next 5 pending items:"
        for i in {1..5}; do
            item=$(jq -r ".items[] | select(.status == \"pending\") | .id" "$PRD_FILE" | sed -n "${i}p")
            if [ -n "$item" ]; then
                title=$(get_item_title "$item")
                priority=$(get_item_priority "$item")
                echo "  - $item: $title ($priority)"
            fi
        done
        ;;

    --next|-n)
        next=$(get_next_item)
        if [ -n "$next" ]; then
            echo "Next item: $next"
            echo "Title: $(get_item_title "$next")"
            echo "Priority: $(get_item_priority "$next")"
            echo "Description: $(get_item_description "$next")"
        else
            echo "No pending items found!"
        fi
        ;;

    --help|-h)
        echo "Ralph - Autonomous AI Agent Loop"
        echo ""
        echo "Usage: ralph.sh [command]"
        echo ""
        echo "Commands:"
        echo "  (no command)  Start the Ralph loop"
        echo "  --status, -s  Show current progress status"
        echo "  --next, -n    Show next pending item"
        echo "  --help, -h    Show this help message"
        echo ""
        echo "Environment Variables:"
        echo "  MAX_ITERATIONS  Maximum iterations to run (default: 100)"
        echo ""
        ;;

    *)
        main
        ;;
esac
