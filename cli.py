"""
cli.py
======
Interactive CLI for the HNI GBSC Product Agent.

Run:
    python cli.py
    python cli.py --mode vector      # force vector search
    python cli.py --mode cypher      # force Cypher
"""

import argparse
import sys
from agent import ask

BANNER = """
=========================================================
   HNI GBSC Product Agent  -  Knowledge Graph AI
   Brands: HON / Allsteel / HNI / Kimball
   Type 'help' for example queries, 'exit' to quit
=========================================================
"""

HELP_TEXT = """
Example queries:
  - Show me HON ergonomic chairs under $600
  - Which Kimball products are GREENGUARD certified?
  - Compare Allsteel and HON desks for a private office
  - What furniture is suitable for open plan offices?
  - Show me products available in Charcoal finish
  - List all Kimball Narrate series products
  - What is the most expensive table in the catalog?
  - Show HON Seating products with BIFMA certification

Commands:
  help    show this message
  exit    quit
"""


def run_cli(mode: str = "auto") -> None:
    print(BANNER)
    while True:
        try:
            # WHAT: blocks until the user types a line and presses Enter
            # WHY:  .strip() removes leading/trailing whitespace so "  exit  "
            #       still matches the "exit" command check below
            question = input("You: ").strip()
        except (KeyboardInterrupt, EOFError):
            # WHAT: Ctrl+C raises KeyboardInterrupt, Ctrl+D/EOF raises EOFError
            # WHY:  catching both means the CLI exits cleanly instead of
            #       printing a Python traceback when the user wants to quit
            # LEARN: exit code 0 = "this program finished successfully" -
            #        a wrapping script can check this to confirm a clean quit
            print("\nGoodbye.")
            sys.exit(0)

        if not question:
            continue
        if question.lower() in ("exit", "quit", "q"):
            print("Goodbye.")
            break
        if question.lower() == "help":
            print(HELP_TEXT)
            continue

        print()
        # WHAT: delegates the actual NL -> Cypher -> answer work to agent.ask()
        # WHY:  cli.py's only job is input/output handling - all the LangChain
        #       logic stays in agent.py, so the agent can also be used from
        #       tests or other scripts without going through this CLI
        result = ask(question, mode=mode)
        print(f"Agent: {result['answer']}")

        if result.get("cypher"):
            print(f"\n[Cypher used]\n{result['cypher']}")
        print()


if __name__ == "__main__":
    # WHAT: defines the --mode flag, restricts it to 3 valid values, defaults to "auto"
    # WHY:  argparse validates this BEFORE run_cli() is called - typing
    #       `--mode banana` fails immediately with a clear usage error,
    #       instead of failing confusingly deep inside agent.ask()
    parser = argparse.ArgumentParser(description="HNI GBSC Product Agent CLI")
    parser.add_argument("--mode", choices=["auto", "cypher", "vector"], default="auto")
    args = parser.parse_args()
    run_cli(mode=args.mode)
