"""Pinned Windsor transport for the reviewed Chat GTP repeat workflow.

Never retry writes or include remote errors/request URLs in user-facing errors.
"""
from __future__ import annotations

import re
from typing import Any

import requests
from jsonschema import Draft202012Validator

from .ads_reporting import ACCOUNT

SOURCE = {
    "ad_id": "120261326586810370", "adset_id": "120261326586450370",
    "campaign_id": "120261326586330370", "creative_id": "29025194737115946",
    "effective_object_story_id": "753883898342613_1087551064209630",
}
ENDPOINT = "https://connectors.windsor.ai/facebook"


class CampaignError(ValueError):
    """Safe message, containing no server text or credentials."""


class CampaignActions:
    def __init__(self, credentials: Any, *, http: Any = None):
        self.credentials = credentials
        self.http = http or requests

    def _request(self, method: str, suffix: str = "", **kwargs: Any) -> Any:
        key = self.credentials.get("windsor-reporting", "WINDSOR_API_KEY")
        if not key:
            raise CampaignError("Save your Windsor key in Ad reports first.")
        params = {"api_key": key, **kwargs.pop("params", {})}
        try:
            response = self.http.request(method, ENDPOINT + suffix, params=params,
                                         timeout=30, allow_redirects=False, **kwargs)
            if response.status_code == 403:
                raise CampaignError("Windsor denied access. Check team write permissions and account access.")
            if response.status_code != 200:
                raise CampaignError("Windsor could not confirm the request. Check Meta before trying again.")
            result = response.json()
            if isinstance(result, dict) and (result.get("error") or result.get("success") is False):
                raise CampaignError("Meta did not confirm the request. Check its account notice.")
            return result
        except CampaignError:
            raise
        except Exception:
            raise CampaignError("Connection outcome unavailable. Check Meta before trying again.") from None

    def catalog(self) -> dict[str, dict]:
        data = self._request("GET", "/actions")
        if isinstance(data, dict):
            data = data.get("result")
        if not isinstance(data, list):
            raise CampaignError("Windsor action discovery is unavailable.")
        return {a["id"]: a["schema"] for a in data
                if isinstance(a, dict) and isinstance(a.get("id"), str) and isinstance(a.get("schema"), dict)}

    def verify_source(self) -> None:
        data = self._request("GET", params={"select_accounts": ACCOUNT,
            "fields": ",".join(["account_id", "account_currency", "account_status", "effective_status", *SOURCE]),
            "date_preset": "last_7dT", "include_objects_without_insights": "true"})
        if not isinstance(data, dict) or data.get("status", "done") != "done":
            raise CampaignError("Source verification is unavailable.")
        rows = data.get("data")
        if not isinstance(rows, list) or data.get("paging") or data.get("next") or data.get("total_rows", len(rows)) != len(rows):
            raise CampaignError("Source verification is incomplete.")
        matching = [r for r in rows if isinstance(r, dict) and str(r.get("ad_id")) == SOURCE["ad_id"]]
        if not matching or any(str(r.get("account_id")) != ACCOUNT or r.get("account_currency") != "USD"
                               or any(str(r.get(k)) != v for k, v in SOURCE.items()) for r in matching):
            raise CampaignError("The original USD account, post and creative could not be verified. No writes allowed.")
        if any(r.get("account_status") != "ACTIVE" or r.get("effective_status") not in {
            "ACTIVE", "PAUSED", "CAMPAIGN_PAUSED", "ADSET_PAUSED", "PENDING_REVIEW", "IN_PROCESS", "PREAPPROVED"
        } for r in matching):
            raise CampaignError("The source account or ad has an unavailable or restricted status. Resolve it in Meta first.")

    @staticmethod
    def validate(catalog: dict, action: str, params: dict) -> None:
        schema = catalog.get(action)
        if not isinstance(schema, dict):
            raise CampaignError("A required Windsor action is unavailable.")
        try:
            Draft202012Validator.check_schema(schema)
            Draft202012Validator(schema).validate(params)
        except Exception:
            raise CampaignError("Windsor's current action schema does not accept this workflow.") from None

    def execute(self, action: str, params: dict) -> Any:
        return self._request("POST", "/actions", json={"account": ACCOUNT, "action": action, "params": params})


def result_id(payload: Any, kind: str) -> str:
    """Only explicit entity identifiers; never fish numbers out of prose."""
    value = payload.get("result", payload) if isinstance(payload, dict) else payload
    if isinstance(value, dict) and not value.get("error") and value.get("success") is not False:
        keys = (kind + "_id", "id") + (("copied_adset_id",) if kind == "adset" else ())
        ids = {str(value[k]) for k in keys if k in value and re.fullmatch(r"[0-9]{5,30}", str(value[k]))}
        if len(ids) == 1:
            return ids.pop()
    raise CampaignError("Windsor did not return an unambiguous entity ID. Reconcile the paused copy in Meta; do not retry.")


def confirmed(payload: Any) -> None:
    value = payload.get("result", payload) if isinstance(payload, dict) else payload
    if isinstance(value, dict) and value.get("success") is True and not value.get("error"):
        return
    # Windsor documents human-readable success messages. Do not interpret arbitrary prose.
    if isinstance(value, str) and len(value) < 1000 and "successfully" in value.lower() \
            and not re.search(r"\b(error|failed|failure|not|unable)\b", value, re.I):
        return
    raise CampaignError("Windsor did not confirm success. Check Meta before any further action.")
