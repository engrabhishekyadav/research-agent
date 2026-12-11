"""
plan_review.py - The terminal screen where YOU approve or edit the plan.
Plain Python (no LangGraph), so it is easy to read and test.
"""
from approve import MAX_QUESTIONS


def review_plan(questions: list[str], input_fn=input) -> list[str]:
    qs = list(questions)
    while True:
        print("\nProposed sub-questions:")
        for i, q in enumerate(qs, 1):
            print(f"  {i}. {q}")
        choice = input_fn("\n[Enter] approve | d 2,3 delete | e 1 edit | a add  > ").strip()

        if not choice:
            if qs:
                return qs
            print("You need at least one question. Add one with 'a'.")
            continue

        command, _, arg = choice.partition(" ")
        command = command.lower()

        if command == "d":
            drop = {int(x) for x in arg.replace(",", " ").split() if x.isdigit()}
            qs = [q for i, q in enumerate(qs, 1) if i not in drop]
        elif command == "e" and arg.strip().isdigit() and 1 <= int(arg) <= len(qs):
            new = input_fn("new text: ").strip()
            if new:
                qs[int(arg) - 1] = new
        elif command == "a":
            if len(qs) >= MAX_QUESTIONS:
                print(f"Maximum {MAX_QUESTIONS} questions (free-tier quota).")
                continue
            new = input_fn("new question: ").strip()
            if new:
                qs.append(new)
        else:
            print("Unknown option. Use Enter, d, e or a.")