"""Product catalogue normalization package."""

from .columns import STANDARD_FIELDS, suggest_column_mapping
from .exports import add_approval_record, build_final_report, catalogue_to_csv, catalogue_to_json, report_to_csv
from .io import CatalogueImportError, load_catalogue
from .pipeline import normalize_catalogue, revalidate_catalogue
from .agent import AgentPlanningError, GoogleGemmaPlanner, OpenAIPlanner, plan_catalogue_operations, plan_to_dict, validate_agent_plan
from .operations import OperationExecutionError, execute_agent_plan

__all__ = [
    "STANDARD_FIELDS",
    "CatalogueImportError",
    "build_final_report",
    "add_approval_record",
    "catalogue_to_csv",
    "catalogue_to_json",
    "load_catalogue",
    "normalize_catalogue",
    "report_to_csv",
    "revalidate_catalogue",
    "suggest_column_mapping",
    "AgentPlanningError",
    "OpenAIPlanner",
    "GoogleGemmaPlanner",
    "OperationExecutionError",
    "execute_agent_plan",
    "plan_catalogue_operations",
    "plan_to_dict",
    "validate_agent_plan",
]
