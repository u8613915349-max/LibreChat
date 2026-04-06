from __future__ import annotations

import os
import uuid
from typing import Dict, List, Optional

from services.param_compare.pdf_fetcher import PDFFetcher
from services.param_compare.web_fetcher import WebFetcher
from services.param_compare.workflow import ParamCompareWorkflow as LegacyParamCompareWorkflow

from .artifact_store import ArtifactStoreV2
from .models import ResumeRequest, ReviewQuestionPayload, RunState, RunStatus, StartRequest, WorkflowResult
from .output.report_builder import build_report
from .pipeline import run_pipeline
from .review.feedback_store import FeedbackStore
from .selectors import extract_explicit_google_sheet_source, parse_chat_request
from .state_store import StateStoreV2, utcnow_iso
from .types.comparison import ComparisonRow


_DEFAULT_V2_SPREADSHEET_ID = "1qtPNLhoaqXDzIdu19vEJhQKkgq28fThH71c8dRDljj8"
_DEFAULT_V2_SPREADSHEET_ENV = "PARAM_COMPARE_V2_DEFAULT_SPREADSHEET_ID"


class ParamCompareV2Workflow:
    def __init__(
        self,
        legacy: LegacyParamCompareWorkflow | None = None,
        state: StateStoreV2 | None = None,
        artifacts: ArtifactStoreV2 | None = None,
        web_fetcher: WebFetcher | None = None,
        pdf_fetcher: PDFFetcher | None = None,
    ) -> None:
        self.legacy = legacy or LegacyParamCompareWorkflow()
        self.state = state or StateStoreV2()
        self.feedback = FeedbackStore(self.state)
        self.artifacts = artifacts or ArtifactStoreV2()
        self.web_fetcher = web_fetcher or WebFetcher()
        self.pdf_fetcher = pdf_fetcher or PDFFetcher()
        self.trace_enabled = str(os.getenv("PARAM_COMPARE_V2_TRACE", "")).strip().lower() in {"1", "true", "yes", "on"}
        self.trace_skus = self._csv_env_set("PARAM_COMPARE_V2_TRACE_SKUS")
        self.trace_families = self._csv_env_set("PARAM_COMPARE_V2_TRACE_FAMILIES")
        self._web_cache: Dict[str, Optional[str]] = {}
        self._pdf_cache: Dict[str, Optional[bytes]] = {}

    def _csv_env_set(self, name: str) -> set[str]:
        raw = str(os.getenv(name, "") or "")
        return {part.strip() for part in raw.split(",") if part.strip()}

    def _should_trace_product(self, product) -> bool:
        if not self.trace_enabled:
            return False
        if not self.trace_skus:
            return True
        return str(getattr(product, "sku", "")) in self.trace_skus

    def _default_spreadsheet_source(self) -> str:
        configured = str(os.getenv(_DEFAULT_V2_SPREADSHEET_ENV, "") or "").strip()
        if configured:
            return configured
        return _DEFAULT_V2_SPREADSHEET_ID

    def _reset_fetch_cache(self) -> None:
        self._web_cache = {}
        self._pdf_cache = {}

    def start(self, req: StartRequest) -> WorkflowResult:
        self._reset_fetch_cache()
        selection_mode = req.selection_mode
        selected_items = req.selected_items
        explicit_spreadsheet_source = req.explicit_spreadsheet_source
        explicit_sheet_gid = req.explicit_sheet_gid
        implicit_mode, implicit_items = parse_chat_request(req.user_request_text)
        implicit_spreadsheet_source, implicit_sheet_gid = extract_explicit_google_sheet_source(req.user_request_text)
        if selection_mode is None and implicit_mode:
            selection_mode = implicit_mode
            selected_items = implicit_items
        if explicit_spreadsheet_source is None and implicit_spreadsheet_source is not None:
            explicit_spreadsheet_source = implicit_spreadsheet_source
        if explicit_sheet_gid is None and implicit_sheet_gid is not None:
            explicit_sheet_gid = implicit_sheet_gid
        if explicit_spreadsheet_source is None:
            explicit_spreadsheet_source = self._default_spreadsheet_source()

        if selection_mode is None:
            return WorkflowResult(status="error", message="Nem sikerült felismerni, mire induljon az adatellenőrzés.")

        file_ref = self.legacy._resolve_input_file(
            req.input_file_path,
            req.attachments,
            req.user_id,
            selection_mode=selection_mode,
            selected_items=selected_items,
            explicit_spreadsheet_source=explicit_spreadsheet_source,
            explicit_sheet_gid=explicit_sheet_gid,
        )
        if file_ref.get("resolve_error_message"):
            return WorkflowResult(status="error", message=str(file_ref["resolve_error_message"]))
        if not file_ref.get("path") and file_ref.get("source_type") != "google_sheet":
            return WorkflowResult(status="error", message="Nem találom az adatellenőrzés forrás Excel vagy Google Sheet elérési útját.")

        input_file_ref = dict(file_ref)
        run_id = str(uuid.uuid4())
        if file_ref.get("path"):
            saved_input = self.artifacts.save_input_file(run_id, str(file_ref["path"]))
            input_file_ref = {"path": saved_input, **{key: value for key, value in file_ref.items() if key != "path"}}

        run = RunState(
            run_id=run_id,
            conversation_id=req.conversation_id,
            user_request_text=req.user_request_text,
            input_file_ref=input_file_ref,
            selection_mode=selection_mode,
            selected_items=selected_items,
            status=RunStatus.CREATED,
            created_at=utcnow_iso(),
            updated_at=utcnow_iso(),
        )
        self.state.create_run(run)
        products = self.legacy._iter_products_from_input_ref(input_file_ref, selection_mode, selected_items)
        if not products:
            run.status = RunStatus.FAILED
            run.error = "No products matched selection"
            self.state.replace_run(run)
            return WorkflowResult(run_id=run.run_id, status="error", message="Nem találtam feldolgozható terméket a kiválasztás alapján.")
        return self._process(run, products, resuming=False)

    def resume(self, req: ResumeRequest) -> WorkflowResult:
        self._reset_fetch_cache()
        run = self.state.get_active_waiting_run(req.conversation_id)
        if not run:
            return WorkflowResult(status="error", message="Nincs függőben lévő review kérdés ehhez a beszélgetéshez.")

        decision = (req.decision or "").strip()
        if decision == "unknown":
            if run.current_question:
                return WorkflowResult(
                    run_id=run.run_id,
                    status="waiting_for_user",
                    message=run.current_question.prompt,
                    question=run.current_question,
                )
            return WorkflowResult(run_id=run.run_id, status="error", message="Hiányzik a review kérdés állapota.")

        self._apply_user_decision(run, decision)
        products = self.legacy._iter_products_from_input_ref(run.input_file_ref, run.selection_mode, run.selected_items)
        return self._process(run, products, resuming=True)

    def _apply_user_decision(self, run: RunState, decision: str) -> None:
        if not run.pending_row_signature:
            return

        decision_to_status = {
            "match": "EGYEZIK",
            "match_and_save": "EGYEZIK",
            "mismatch": "ELTERES",
            "mismatch_and_save": "ELTERES",
            "skip": "REVIEW",
        }
        status = decision_to_status.get(decision)
        if not status:
            return

        run.row_decisions[run.pending_row_signature] = status
        if decision in {"match_and_save", "mismatch_and_save"}:
            self.feedback.save(run.pending_row_signature, status)

        self.state.append_event(
            run.run_id,
            "user_decision",
            {
                "decision": decision,
                "status": status,
                "signature": run.pending_row_signature,
            },
        )
        run.current_question = None
        run.pending_row_signature = None
        run.status = RunStatus.RESUMING
        self.state.replace_run(run)

    def _process(self, run: RunState, products: List, resuming: bool) -> WorkflowResult:
        run.status = RunStatus.RESUMING if resuming else RunStatus.RUNNING
        self.state.replace_run(run)

        for product_index in range(run.current_product_cursor, len(products)):
            product = products[product_index]
            rows = self._process_product(run, product)
            row_start_index = run.current_row_cursor if product_index == run.current_product_cursor else 0

            for row_index in range(row_start_index, len(rows)):
                row = rows[row_index]
                row.sku = str(getattr(product, "sku", None) or row.product_id)
                row.product_name = str(getattr(product, "product_name", None) or row.product_id)
                row = self._apply_saved_decision(row, run)
                signature = self._row_signature(row)
                if row.status == "REVIEW" and row.review_action == "ask_user":
                    question = self._question_for_row(run.run_id, row)
                    run.current_product_cursor = product_index
                    run.current_row_cursor = row_index
                    run.current_question = question
                    run.pending_row_signature = signature
                    run.status = RunStatus.WAITING_USER_DECISION
                    self.state.replace_run(run)
                    self.state.save_question(run.run_id, question)
                    return WorkflowResult(
                        run_id=run.run_id,
                        status="waiting_for_user",
                        message=question.prompt,
                        question=question,
                    )

                run.processed_rows.append(self._row_to_dict(row))
                run.current_product_cursor = product_index
                run.current_row_cursor = row_index + 1
                self.state.replace_run(run)

            run.current_row_cursor = 0
            self.state.replace_run(run)

        output_path = self.artifacts.output_report_path(run.run_id)
        rows = [ComparisonRow(**row) for row in run.processed_rows]
        summary = self._summarize(rows)
        build_report(output_path, rows, summary)
        run.output_file_ref = {"path": output_path, "download_url": self.artifacts.download_url(run.run_id)}
        run.summary = summary
        run.status = RunStatus.DONE
        self.state.replace_run(run)
        self.state.append_event(run.run_id, "output_ready", run.output_file_ref)
        return WorkflowResult(
            run_id=run.run_id,
            status="done",
            message="Elkészült az adatellenőrzés.",
            download_url=self.artifacts.download_url(run.run_id),
            summary=summary,
        )

    def _process_product(self, run: RunState, product) -> List[ComparisonRow]:
        web_html = self._fetch_web_html(product.web_url)
        pdf_bytes = self._fetch_pdf_bytes(product.pdf_url)
        trace_payload: Dict[str, object] | None = None
        if self._should_trace_product(product):
            trace_payload = {
                "sku": str(getattr(product, "sku", "")),
                "web_url": getattr(product, "web_url", None),
                "pdf_url": getattr(product, "pdf_url", None),
                "web_html_available": web_html is not None,
                "pdf_bytes_available": pdf_bytes is not None,
            }
        rows = run_pipeline(
            product,
            web_html=web_html,
            pdf_bytes=pdf_bytes,
            trace=trace_payload,
            trace_families=self.trace_families or None,
        )
        if trace_payload is not None:
            self.state.append_event(run.run_id, "pipeline_trace", trace_payload)
        return rows

    def _apply_saved_decision(self, row: ComparisonRow, run: RunState) -> ComparisonRow:
        signature = self._row_signature(row)
        manual_status = run.row_decisions.get(signature)
        feedback_status = self.feedback.resolve(signature)
        resolved_status = manual_status or feedback_status
        if not resolved_status:
            return row
        row.status = resolved_status
        row.note = "review_dontes" if manual_status else "feedback_dontes"
        return row

    def _question_for_row(self, run_id: str, row: ComparisonRow) -> ReviewQuestionPayload:
        return ReviewQuestionPayload(
            run_id=run_id,
            product_id=row.product_id,
            canonical_family=row.canonical_family,
            display_name=row.display_name,
            excel_value=row.excel_value,
            web_value=row.web_value,
            pdf_value=row.pdf_value,
            prompt=(
                f"Review szükséges: {row.display_name}\n"
                f"Excel: {row.excel_value or '-'}\n"
                f"Web: {row.web_value or '-'}\n"
                f"PDF: {row.pdf_value or '-'}\n"
                "Válaszolj így: egyezik / eltérés / kihagy / egyezik és mentsd / eltérés és mentsd"
            ),
        )

    def _fetch_web_html(self, url: Optional[str]) -> Optional[str]:
        if not url:
            return None
        if url in self._web_cache:
            return self._web_cache[url]
        try:
            html, _ = self.web_fetcher.fetch(url)
            self._web_cache[url] = html
            return html
        except Exception:
            self._web_cache[url] = None
            return None

    def _fetch_pdf_bytes(self, url: Optional[str]) -> Optional[bytes]:
        if not url:
            return None
        if url in self._pdf_cache:
            return self._pdf_cache[url]
        try:
            payload = self.pdf_fetcher.fetch_bytes(url)
            self._pdf_cache[url] = payload
            return payload
        except Exception:
            self._pdf_cache[url] = None
            return None

    def _row_signature(self, row: ComparisonRow) -> str:
        parts = [
            row.product_id,
            row.canonical_family,
            row.excel_value or "",
            row.web_value or "",
            row.pdf_value or "",
        ]
        return "|".join(parts)

    def _row_to_dict(self, row: ComparisonRow) -> Dict[str, object]:
        return {
            "product_id": row.product_id,
            "canonical_family": row.canonical_family,
            "display_name": row.display_name,
            "sku": row.sku,
            "product_name": row.product_name,
            "excel_label": row.excel_label,
            "excel_value": row.excel_value,
            "web_label": row.web_label,
            "web_value": row.web_value,
            "pdf_label": row.pdf_label,
            "pdf_value": row.pdf_value,
            "status": row.status,
            "confidence": row.confidence,
            "note": row.note,
            "review_action": row.review_action,
        }

    def _summarize(self, rows: List[ComparisonRow]) -> dict[str, int]:
        return {
            "rows_total": len(rows),
            "matches": sum(1 for row in rows if row.status == "EGYEZIK"),
            "mismatches": sum(1 for row in rows if row.status == "ELTERES"),
            "missing": sum(1 for row in rows if row.status.startswith("HIANYZIK")),
            "review": sum(1 for row in rows if row.status == "REVIEW"),
        }
