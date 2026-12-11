"""
main.py - Run the agent from the terminal, with saved runs and plan approval.

Usage:
    python main.py "your topic"                 new run; you approve the plan
    python main.py "your topic" --no-approve    new run; skip the approval step
    python main.py --list                       show saved runs
    python main.py --resume <run id>            continue a saved run

Every run is saved in agent.db (full graph state) and runs.db (id, topic, status).
"""
import argparse
import sqlite3
import uuid

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

import runs
from graph import build_graph
from plan_review import review_plan

CHECKPOINT_DB = "agent.db"
DEFAULT_TOPIC = "Impact of GST changes on small businesses in India"
MAX_CONCURRENCY = 2      # keep low on free tiers
CONTINUE = "continue"    # marker: carry on from the last checkpoint


def show(node_name: str, update) -> None:
    """Print one progress line (or block) for a finished node."""
    if not isinstance(update, dict):   # e.g. the '__interrupt__' marker
        return
    if node_name == "plan":
        print("--- plan done ---")
        for i, q in enumerate(update["sub_questions"], 1):
            print(f"  {i}. {q}")
    elif node_name == "approve_plan":
        print(f"--- plan approved ({len(update['sub_questions'])} questions) ---\n")
    elif node_name == "research":
        for f in update["findings"]:
            print(f"--- research done: {f['question']}")
    elif node_name == "reflect":
        print("--- reflect done ---")
        for g in update.get("gaps", []):
            print(f"  gap -> {g}")
    elif node_name == "write_report":
        print("--- report drafted ---")
    elif node_name == "verify":
        print("--- verification done ---")


def run_stream(app, graph_input, config) -> None:
    for step in app.stream(graph_input, config=config, stream_mode="updates"):
        for node_name, update in step.items():
            show(node_name, update)


def waiting_for_approval(snapshot) -> bool:
    return any(getattr(task, "interrupts", None) for task in snapshot.tasks)


def drive(app, config, first_input) -> str:
    """
    Run until the graph is finished. Whenever it pauses for approval, show the
    plan, collect the edits, and resume with Command(resume=...).
    """
    next_input = first_input
    for _ in range(10):
        if next_input == CONTINUE:
            run_stream(app, None, config)          # continue from the last checkpoint
        elif next_input is not None:
            run_stream(app, next_input, config)

        snapshot = app.get_state(config)
        if not snapshot.next:                      # nothing left to run: finished
            return snapshot.values.get("final_report", "")

        if waiting_for_approval(snapshot):
            approved = review_plan(snapshot.values.get("sub_questions", []))
            next_input = Command(resume=approved)
        else:
            next_input = CONTINUE                  # e.g. an earlier run stopped midway
    raise RuntimeError("The graph kept pausing; giving up after 10 rounds.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("topic", nargs="*", help="what to research")
    parser.add_argument("--resume", metavar="RUN_ID", help="continue a saved run")
    parser.add_argument("--list", action="store_true", help="list saved runs")
    parser.add_argument("--no-approve", action="store_true", help="skip plan approval")
    args = parser.parse_args()

    run_db = runs.connect()

    if args.list:
        rows = runs.list_runs(run_db)
        if not rows:
            print("No saved runs yet.")
        for thread_id, topic, status, created in rows:
            print(f"{thread_id}  {created}  {status:10s}  {topic}")
        return

    conn = sqlite3.connect(CHECKPOINT_DB, check_same_thread=False)
    app = build_graph(
        checkpointer=SqliteSaver(conn),
        require_approval=bool(args.resume) or not args.no_approve,
    )

    if args.resume:
        thread_id = args.resume
        config = {"configurable": {"thread_id": thread_id}, "max_concurrency": MAX_CONCURRENCY}
        snapshot = app.get_state(config)
        if not snapshot.values:
            print("No saved run with that id. Use: python main.py --list")
            return
        print(f"Resuming run {thread_id}: {snapshot.values.get('topic', '')}\n")
        first_input = None
    else:
        topic = " ".join(args.topic) or DEFAULT_TOPIC
        thread_id = uuid.uuid4().hex[:8]
        config = {"configurable": {"thread_id": thread_id}, "max_concurrency": MAX_CONCURRENCY}
        runs.add_run(run_db, thread_id, topic)
        print(f"Run id: {thread_id}\nTopic: {topic}\n")
        first_input = {"topic": topic}

    try:
        report = drive(app, config, first_input)
    except KeyboardInterrupt:
        print(f"\n\nPaused. Resume later with: python main.py --resume {thread_id}")
        return

    runs.set_status(run_db, thread_id, "done")
    with open("report.md", "w", encoding="utf-8") as fh:
        fh.write(report)
    print("\n" + "=" * 70 + "\n")
    print(report)
    print("=" * 70)
    print(f"Saved to report.md   (run id: {thread_id})")


if __name__ == "__main__":
    main()