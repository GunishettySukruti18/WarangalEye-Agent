
"""
Planner Agent for WarangalEye.
Decides the order of tasks in the daily workflow.
"""


def create_daily_plan():
    """Create an ordered plan for the daily research workflow."""

    plan = [
        {
            "step": 1,
            "agent": "Researcher",
            "task": "Search for eye hospitals and ophthalmologists in Warangal."
        },
        {
            "step": 2,
            "agent": "Extractor",
            "task": "Extract hospital and doctor information into structured data."
        },
        {
            "step": 3,
            "agent": "Validator",
            "task": "Validate extracted information and source URLs."
        },
        {
            "step": 4,
            "agent": "Change Detector",
            "task": "Compare current information with previously stored records."
        },
        {
            "step": 5,
            "agent": "Database",
            "task": "Save validated hospital information."
        },
        {
            "step": 6,
            "agent": "Writer",
            "task": "Generate the daily HTML email digest."
        },
        {
            "step": 7,
            "agent": "Sender",
            "task": "Send the digest through Gmail."
        }
    ]

    return plan


def display_daily_plan():
    """Display the planned workflow."""

    plan = create_daily_plan()

    print("\n========== WARANGALEYE DAILY PLAN ==========")

    for item in plan:
        print(f"\nStep {item['step']}: {item['agent']}")
        print(f"Task: {item['task']}")

    print("\nPlanning completed successfully!")


if __name__ == "__main__":
    display_daily_plan()
