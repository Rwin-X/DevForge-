"""Example project used at first start."""
from .model import CapexItem, CostItem, Product, Project


def sample_project() -> Project:
    return Project(
        name="Sample manufacturing plant",
        description="Two-product plant, part of Product A exported",
        products=[
            Product("Product A", "t", 10000.0, 1200.0, 115.0, 0.3),
            Product("Product B", "t", 5000.0, 800.0, 0.0, 0.0),
        ],
        capex=[
            CapexItem("Land", "land", 500_000.0, 0.0, 0),
            CapexItem("Site preparation", "site", 400_000.0, 0.0, 20),
            CapexItem("Buildings", "civil", 3_000_000.0, 0.0, 20),
            CapexItem("Production line", "machinery", 6_500_000.0, 0.6, 10),
            CapexItem("Utilities and workshops", "auxiliary", 900_000.0, 0.3, 10),
            CapexItem("Waste treatment", "environment", 300_000.0, 0.0, 10),
            CapexItem("Engineering and supervision", "overheads", 600_000.0, 0.2, 10),
            CapexItem("Start-up and training", "preproduction", 500_000.0, 0.0, 5),
        ],
        costs=[
            CostItem("Main raw materials", "raw", 5_000_000.0, 0.4, "var", 0),
            CostItem("Packaging and chemicals", "supplies", 400_000.0, 0.2, "var", 0),
            CostItem("Water and steam", "utilities", 350_000.0, 0.0, "var", 0),
            CostItem("Electricity and fuel", "energy", 600_000.0, 0.0, "var", 0),
            CostItem("Spare parts", "spares", 250_000.0, 0.5, "var", 0),
            CostItem("Repairs and maintenance", "maintenance", 500_000.0, 0.1, "fix", 0),
            CostItem("Technology license", "royalties", 300_000.0, 1.0, "var", 1),
            CostItem("Wages and salaries", "labor", 1_200_000.0, 0.0, "fix", 0),
            CostItem("Property and local taxes", "taxes", 100_000.0, 0.0, "fix", 0),
            CostItem("Factory overhead", "overhead", 350_000.0, 0.0, "fix", 0),
            CostItem("Administration", "admin", 450_000.0, 0.0, "fix", 0),
            CostItem("Warehouse lease", "rent", 200_000.0, 0.0, "fix", 0),
            CostItem("Marketing and distribution", "marketing", 300_000.0, 0.0, "fix", 0),
        ],
    )
