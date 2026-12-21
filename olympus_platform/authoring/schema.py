"""JSON contracts for AI-authored items (olympus-authoring/1).

The author model returns a *structured mathematical object*, not prose: hidden definitions, assertions that
must hold, the student-visible text, and per part an answer in SymPy syntax with an optional `check` that
recomputes it from the definitions. Nothing the model says is trusted until the CAS and an independent solver
agree with it.
"""

TASK_TYPES = [
    "evaluate", "solve_equation", "solve_inequality", "differentiate", "antidifferentiate", "definite_integral",
    "area", "stationary_points", "optimise", "rate_of_change", "tangent_normal", "domain_range", "inverse_function",
    "composite_function", "transformation", "graph_features", "find_parameter", "parameter_condition",
    "model_construction", "interpret", "probability_discrete", "expectation_variance", "binomial", "normal",
    "continuous_pdf", "sample_proportion", "confidence_interval", "show_that", "explain_justify", "other",
]

ANSWER_KINDS = ["value", "expression", "interval", "set", "equation", "coordinates", "statement"]

_STR = {"type": "string"}
_STRS = {"type": "array", "items": _STR}

PART = {
    "type": "object",
    "properties": {
        "label": _STR,
        "text": _STR,
        "marks": {"type": "integer"},
        "task_type": {"type": "string", "enum": TASK_TYPES},
        "depends_on": _STRS,
        "answer_kind": {"type": "string", "enum": ANSWER_KINDS},
        "answer_sympy": _STR,
        "answer_display": _STR,
        "check": _STR,
        "worked_solution": _STRS,
        "rubric": {"type": "array", "items": {"type": "object", "properties": {"marks": {"type": "integer"}, "criterion": _STR},
                                               "required": ["marks", "criterion"], "additionalProperties": False}},
        "common_errors": _STRS,
    },
    "required": ["label", "text", "marks", "task_type", "depends_on", "answer_kind", "answer_sympy", "answer_display", "check",
                 "worked_solution", "rubric", "common_errors"],
    "additionalProperties": False,
}

ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "title": _STR,
        "nodes": _STRS,
        "kind": {"type": "string", "enum": ["extended_response", "short_answer", "multiple_choice"]},
        "context_domain": _STR,
        "stem": _STR,
        "definitions": {"type": "array", "items": {"type": "object", "properties": {"name": _STR, "variable": _STR, "expr": _STR,
                                                                                   "domain": _STR},
                                                   "required": ["name", "variable", "expr", "domain"], "additionalProperties": False}},
        "assertions": {"type": "array", "items": {"type": "object", "properties": {"claim": _STR, "why": _STR},
                                                  "required": ["claim", "why"], "additionalProperties": False}},
        "figure": {"type": "object", "properties": {"show": {"type": "boolean"}, "functions": _STRS, "x_min": {"type": "number"},
                                                    "x_max": {"type": "number"}, "y_min": {"type": "number"}, "y_max": {"type": "number"},
                                                    "caption": _STR},
                   "required": ["show", "functions", "x_min", "x_max", "y_min", "y_max", "caption"], "additionalProperties": False},
        "options": _STRS,
        "correct_option": _STR,
        "distractors": {"type": "array", "items": {"type": "object", "properties": {"option": _STR, "misconception": _STR},
                                                   "required": ["option", "misconception"], "additionalProperties": False}},
        "parts": {"type": "array", "items": PART},
        "design": {"type": "object", "properties": {
            "mathematical_objects": _STRS, "reasoning_path": _STR, "solution_strategy": _STR,
            "cognitive_demand": {"type": "string", "enum": ["routine", "multi_step", "modelling", "reasoning", "parameter_analysis"]},
            "minutes": {"type": "number"}, "technology": {"type": "string", "enum": ["free", "cas"]}, "why_original": _STR},
            "required": ["mathematical_objects", "reasoning_path", "solution_strategy", "cognitive_demand", "minutes", "technology",
                         "why_original"], "additionalProperties": False},
    },
    "required": ["title", "nodes", "kind", "context_domain", "stem", "definitions", "assertions", "figure", "options",
                 "correct_option", "distractors", "parts", "design"],
    "additionalProperties": False,
}

SOLVE_SCHEMA = {
    "type": "object",
    "properties": {"answers": {"type": "array", "items": {"type": "object", "properties": {
        "label": _STR, "answer_sympy": _STR, "confidence": {"type": "number"}, "note": _STR},
        "required": ["label", "answer_sympy", "confidence", "note"], "additionalProperties": False}},
        "choice": _STR, "problems_with_question": _STRS},
    "required": ["answers", "choice", "problems_with_question"],
    "additionalProperties": False,
}

REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["accept", "revise", "reject"]},
        "curriculum_fit": {"type": "string", "enum": ["in_scope", "borderline", "out_of_scope"]},
        "technology_fit": {"type": "string", "enum": ["fits", "does_not_fit"]},
        "mathematically_sound": {"type": "boolean"},
        "context_consistent": {"type": "boolean"},
        "unambiguous": {"type": "boolean"},
        "answer_leak_in_student_text": {"type": "boolean"},
        "mc_single_correct": {"type": "string", "enum": ["yes", "no", "not_mc"]},
        "difficulty_1_to_5": {"type": "integer"},
        "estimated_minutes": {"type": "number"},
        "teaching_value": {"type": "string", "enum": ["high", "adequate", "low"]},
        "issues": _STRS,
        "required_changes": _STRS,
    },
    "required": ["verdict", "curriculum_fit", "technology_fit", "mathematically_sound", "context_consistent", "unambiguous",
                 "answer_leak_in_student_text", "mc_single_correct", "difficulty_1_to_5", "estimated_minutes", "teaching_value",
                 "issues", "required_changes"],
    "additionalProperties": False,
}

TAG_SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {
        "id": _STR, "function_families": _STRS, "context_domain": _STR,
        "parts": {"type": "array", "items": {"type": "object", "properties": {
            "label": _STR, "task_type": {"type": "string", "enum": TASK_TYPES}, "uses_previous_part": {"type": "boolean"}},
            "required": ["label", "task_type", "uses_previous_part"], "additionalProperties": False}},
        "solution_strategy": _STR},
        "required": ["id", "function_families", "context_domain", "parts", "solution_strategy"], "additionalProperties": False}}},
    "required": ["items"],
    "additionalProperties": False,
}
