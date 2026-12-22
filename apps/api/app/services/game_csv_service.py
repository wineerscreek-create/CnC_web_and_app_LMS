"""CSV Validation and Ingestion Service for Game Question Sets."""
from __future__ import annotations

import csv
import io
from typing import Any
from app.db.postgres import get_pg_connection

VALID_COLUMNS = {
    "question", "option_a", "option_b", "option_c", "option_d",
    "answer", "tag", "eedi_parameter", "weight"
}

DIFFICULTY_MAP = {
    "BEGINNER": "BEGINNER",
    "LOW": "BEGINNER",
    "EASY": "BEGINNER",
    "INTERMEDIATE": "INTERMEDIATE",
    "MEDIUM": "INTERMEDIATE",
    "MID": "INTERMEDIATE",
    "ADVANCED": "ADVANCED",
    "HIGH": "ADVANCED",
    "HARD": "ADVANCED",
}

ANSWER_MAP = {
    "A": 0, "B": 1, "C": 2, "D": 3,
    "0": 0, "1": 1, "2": 2, "3": 3,
    0: 0, 1: 1, 2: 2, 3: 3
}


class GameCSVService:
    @staticmethod
    async def get_valid_eedi_parameters() -> set[str]:
        """Fetch all recognized evaluation parameter codes from the database."""
        async with get_pg_connection() as conn:
            rows = await conn.fetch("SELECT code FROM evaluation_parameters")
            return {r["code"] for r in rows}

    @classmethod
    async def validate_csv(cls, file_content: str | bytes) -> dict[str, Any]:
        """
        Server-side validation for question CSV upload.
        Returns:
            {
                "is_valid": bool,
                "total_rows": int,
                "valid_count": int,
                "invalid_count": int,
                "errors": list[{"row": int, "column": str, "message": str}],
                "valid_rows": list[dict],
                "preview": list[dict]
            }
        """
        if isinstance(file_content, bytes):
            # Detect utf-8 or latin-1
            try:
                text = file_content.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = file_content.decode("latin-1")
        else:
            text = file_content

        valid_params = await cls.get_valid_eedi_parameters()

        reader = csv.DictReader(io.StringIO(text.strip()))
        if not reader.fieldnames:
            return {
                "is_valid": False,
                "total_rows": 0,
                "valid_count": 0,
                "invalid_count": 0,
                "errors": [{"row": 0, "column": "headers", "message": "CSV file is empty or missing headers."}],
                "valid_rows": [],
                "preview": []
            }

        # Normalize field names (lowercase, strip whitespace)
        normalized_headers = {name.strip().lower(): name for name in reader.fieldnames if name}
        missing_required = VALID_COLUMNS - set(normalized_headers.keys())
        if missing_required:
            return {
                "is_valid": False,
                "total_rows": 0,
                "valid_count": 0,
                "invalid_count": 0,
                "errors": [{
                    "row": 1,
                    "column": "headers",
                    "message": f"Missing required columns: {', '.join(sorted(missing_required))}"
                }],
                "valid_rows": [],
                "preview": []
            }

        errors: list[dict[str, Any]] = []
        valid_rows: list[dict[str, Any]] = []

        for row_idx, raw_row in enumerate(reader, start=2):
            # Normalize row keys
            row = {k.strip().lower(): (v.strip() if v else "") for k, v in raw_row.items() if k}

            row_has_error = False

            # Question
            question = row.get("question", "")
            if not question:
                errors.append({"row": row_idx, "column": "question", "message": "Question text cannot be blank."})
                row_has_error = True

            # Options
            opt_a = row.get("option_a", "")
            opt_b = row.get("option_b", "")
            opt_c = row.get("option_c", "")
            opt_d = row.get("option_d", "")

            if not (opt_a and opt_b and opt_c and opt_d):
                errors.append({
                    "row": row_idx,
                    "column": "options",
                    "message": "All four options (option_a, option_b, option_c, option_d) must be populated."
                })
                row_has_error = True

            # Answer
            raw_ans = row.get("answer", "").upper()
            if raw_ans not in ANSWER_MAP:
                errors.append({
                    "row": row_idx,
                    "column": "answer",
                    "message": f"Invalid answer '{raw_ans}'. Must be A, B, C, D or 0, 1, 2, 3."
                })
                row_has_error = True
            answer_idx = ANSWER_MAP.get(raw_ans, 0)

            # EEDI parameter
            eedi_param = row.get("eedi_parameter", "").upper()
            if eedi_param not in valid_params:
                errors.append({
                    "row": row_idx,
                    "column": "eedi_parameter",
                    "message": f"Unknown EEDI parameter '{eedi_param}'. Supported catalogue includes: COM01-COM08, BEH01-BEH10, CNF01-CNF04, INT01-INT04."
                })
                row_has_error = True

            # Weight
            raw_weight = row.get("weight", "1.0")
            try:
                weight = float(raw_weight)
                if weight <= 0:
                    raise ValueError()
            except ValueError:
                errors.append({
                    "row": row_idx,
                    "column": "weight",
                    "message": f"Weight must be a positive number. Found '{raw_weight}'."
                })
                row_has_error = True
                weight = 1.0

            # Difficulty (optional, defaults to INTERMEDIATE)
            raw_diff = row.get("difficulty", "INTERMEDIATE").upper()
            diff = DIFFICULTY_MAP.get(raw_diff, "INTERMEDIATE")

            if not row_has_error:
                valid_rows.append({
                    "question": question,
                    "option_a": opt_a,
                    "option_b": opt_b,
                    "option_c": opt_c,
                    "option_d": opt_d,
                    "answer_index": answer_idx,
                    "tag": row.get("tag") or "General",
                    "eedi_parameter": eedi_param,
                    "weight": weight,
                    "difficulty": diff,
                    "explanation": row.get("explanation") or f"Correct answer is option {raw_ans}.",
                    "scenario": row.get("scenario") or None,
                    "passage": row.get("passage") or None,
                    "lock_type": row.get("lock_type") or None,
                })

        total_rows = len(valid_rows) + len(errors)
        is_valid = len(errors) == 0 and len(valid_rows) > 0

        return {
            "is_valid": is_valid,
            "total_rows": total_rows,
            "valid_count": len(valid_rows),
            "invalid_count": len(errors),
            "errors": errors,
            "valid_rows": valid_rows,
            "preview": valid_rows[:5]
        }

    @classmethod
    async def get_template_schema(cls, game: dict[str, Any]) -> dict[str, Any]:
        """Return authoritative CSV schema, valid values, and 2 sample rows for a specific game."""
        valid_params_set = await cls.get_valid_eedi_parameters()
        game_params_raw = [str(p).upper() for p in (game.get("supported_parameters") or []) if p]
        game_params = [p for p in game_params_raw if p in valid_params_set]
        fallback_params = sorted(valid_params_set)
        effective_params = game_params if game_params else fallback_params[:6]

        p1 = effective_params[0] if len(effective_params) >= 1 else "COM01"
        p2 = effective_params[1] if len(effective_params) >= 2 else p1
        game_code = str(game.get("code") or "game")
        game_title = str(game.get("title") or game_code)
        category = str(game.get("category") or "General")

        required_columns = [
            {"name": "question", "required": True, "description": "Question prompt text (non-empty)"},
            {"name": "option_a", "required": True, "description": "Choice A text"},
            {"name": "option_b", "required": True, "description": "Choice B text"},
            {"name": "option_c", "required": True, "description": "Choice C text"},
            {"name": "option_d", "required": True, "description": "Choice D text"},
            {"name": "answer", "required": True, "description": "Correct option: A, B, C, D (or 0, 1, 2, 3)"},
            {"name": "tag", "required": True, "description": "Topic or skill tag (e.g. Comprehension, Logic)"},
            {"name": "eedi_parameter", "required": True, "description": "Valid EEDI parameter code from catalogue"},
            {"name": "weight", "required": True, "description": "Positive numeric weight (e.g. 1.0, 1.5, 2.0)"},
        ]
        optional_columns = [
            {"name": "difficulty", "required": False, "description": "BEGINNER (EASY/LOW), INTERMEDIATE (MEDIUM/MID), or ADVANCED (HIGH/HARD). Default: INTERMEDIATE"},
            {"name": "explanation", "required": False, "description": "Explanation shown after answering"},
            {"name": "scenario", "required": False, "description": "Optional scenario context for situational games"},
            {"name": "passage", "required": False, "description": "Optional reading passage for comprehension games"},
            {"name": "lock_type", "required": False, "description": "Optional puzzle/lock identifier (e.g. escape games)"},
        ]

        # Include only the columns actually supported by GameCSVService + engine
        code_lower = game_code.lower()
        include_passage = any(k in code_lower or k in category.lower() for k in ("read", "comprehension", "detective"))
        include_scenario = any(k in code_lower or k in category.lower() for k in ("email", "inbox", "scenario", "chat", "debate", "escape"))
        include_lock = "escape" in code_lower

        headers = [c["name"] for c in required_columns] + ["difficulty", "explanation"]
        if include_scenario:
            headers.append("scenario")
        if include_passage:
            headers.append("passage")
        if include_lock:
            headers.append("lock_type")

        row1: dict[str, str] = {
            "question": f"Sample question 1 for {game_title}: which response best demonstrates clear communication?",
            "option_a": "State the key point concisely with supporting context",
            "option_b": "Avoid answering the question directly",
            "option_c": "Use vague filler phrases without structure",
            "option_d": "Leave out the requested action item",
            "answer": "A",
            "tag": category,
            "eedi_parameter": p1,
            "weight": "1.0",
            "difficulty": "BEGINNER",
            "explanation": "Clear, concise, structured communication is option A.",
        }
        row2: dict[str, str] = {
            "question": f"Sample question 2 for {game_title}: how should you prioritize an urgent workplace task?",
            "option_a": "Ignore the deadline until asked again",
            "option_b": "Break it down, confirm impact, and communicate the timeline",
            "option_c": "Handle low-impact items first without notice",
            "option_d": "Stop replying to stakeholders",
            "answer": "B",
            "tag": category,
            "eedi_parameter": p2,
            "weight": "1.5",
            "difficulty": "INTERMEDIATE",
            "explanation": "Confirming impact and communicating clearly ensures reliable delivery.",
        }
        if include_scenario:
            row1["scenario"] = "A project stakeholder asks for a quick status update before a client call."
            row2["scenario"] = "Two deadlines overlap on the same afternoon."
        if include_passage:
            row1["passage"] = "Effective teams share concise updates that highlight progress, blockers, and next steps."
            row2["passage"] = "Prioritization depends on urgency, business impact, and stakeholder expectations."
        if include_lock:
            row1["lock_type"] = "keypad"
            row2["lock_type"] = "cipher"

        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        writer.writerow(row1)
        writer.writerow(row2)

        return {
            "gameId": str(game.get("id") or ""),
            "gameCode": game_code,
            "gameTitle": game_title,
            "category": category,
            "headers": headers,
            "requiredColumns": required_columns,
            "optionalColumns": [c for c in optional_columns if c["name"] in headers],
            "validAnswers": ["A", "B", "C", "D", "0", "1", "2", "3"],
            "validDifficulties": ["BEGINNER", "INTERMEDIATE", "ADVANCED"],
            "difficultyAliases": DIFFICULTY_MAP,
            "validEediParameters": effective_params,
            "allEediParametersCount": len(valid_params_set),
            "weightFormat": "Positive decimal number (> 0), e.g. 1.0, 1.5, 2.0",
            "sampleRows": [row1, row2],
            "csvContent": buf.getvalue(),
            "filename": f"{game_code}_question_template.csv",
        }
