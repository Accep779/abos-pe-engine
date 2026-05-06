#!/usr/bin/env python3
"""
Standalone prompt validation script.
Does not depend on LiveKit modules.
"""
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from prompts import get_prompt_manager, list_prompts, get_prompt, initialize

def main():
    print("Prompt Management System - Validation")
    print("=" * 50)

    # Initialize and validate all prompts
    initialize()

    print("\n")

    # Show available prompts
    print("Available prompts:")
    for prompt_name in list_prompts():
        print(f"  - {prompt_name}")

    # Test rendering each prompt
    print("\n")
    for prompt_name in list_prompts():
        manager = get_prompt_manager()

        print(f"\nTesting: {prompt_name}")
        print("-" * 30)

        # Test default
        try:
            default = get_prompt(prompt_name)
            print(f"  [OK] Default prompt: {len(default)} chars")
        except Exception as e:
            print(f"  [FAIL] Default prompt: {e}")

        # Test with variables
        try:
            with_vars = get_prompt(
                prompt_name,
                current_question="Test question?",
                responses={"timeline": "immediate", "budget": "confirmed"},
                pain_points=["slow", "expensive"]
            )
            print(f"  [OK] With variables: {len(with_vars)} chars")
        except Exception as e:
            print(f"  [FAIL] With variables: {e}")

        # Test variants
        variants = manager.list_variants(prompt_name)
        if variants:
            print(f"  Variants: {', '.join(variants)}")
            for variant in variants:
                try:
                    v_prompt = get_prompt(prompt_name, variant=variant)
                    print(f"    [OK] {variant}: {len(v_prompt)} chars")
                except Exception as e:
                    print(f"    [FAIL] {variant}: {e}")

    print("\n")
    print("=" * 50)
    print("Validation complete!")

if __name__ == "__main__":
    main()
