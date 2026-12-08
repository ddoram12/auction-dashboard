import os
import json
from datetime import datetime
from typing import Dict, List, Any, Optional

STATUS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "collection_status.json")


def _friendly_error_message(raw_err: str) -> str:
    """기술적인 파이썬/네트워크 오류 메시지를 비개발자도 이해하기 쉬운 한국어로 변환합니다."""
    if not raw_err:
        return ""
    low = raw_err.lower()
    if "timed out" in low or "timeout" in low:
        return "사이트 응답 지연 (접속 시간 초과)"
    if "connection" in low or "remotedisconnected" in low or "ssl" in low:
        return "사이트 연결 차단 또는 네트워크 불안정"
    if "404" in low or "403" in low or "500" in low or "502" in low or "503" in low or "http" in low:
        return f"홈페이지 서버 오류 ({raw_err[:60]})"
    if "json" in low or "expecting value" in low or "xml" in low:
        return "홈페이지 데이터 형식 변경 (구조 분석 필요)"
    if "api" in low and "key" in low:
        return "API 키 인증 오류 또는 일일 허용량 초과"
    return raw_err[:100]


def make_entry(category: str, name: str, count: int, error: str = "", ok: Optional[bool] = None) -> Dict[str, Any]:
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    friendly_err = _friendly_error_message(error) if error else ""

    if error or ok is False:
        status = "error"
        reason = friendly_err or "수집 중 오류 발생"
    elif count <= 0:
        status = "warning"
        reason = "수집된 매물이 0건입니다 (사이트 구조 변경 또는 일시적 장애 가능)"
    else:
        status = "ok"
        reason = "정상 수집"

    return {
        "category": category,
        "name": name,
        "status": status,
        "count": int(count),
        "reason": reason,
        "raw_error": error[:200] if error else "",
        "updated_at": now_str,
    }


def load_collection_status() -> Dict[str, Any]:
    if os.path.exists(STATUS_FILE):
        try:
            with open(STATUS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict) and "sources" in data:
                    return data
        except Exception:
            pass
    return {"last_updated": "", "sources": {}}


def save_collection_status(data: Dict[str, Any]) -> None:
    try:
        with open(STATUS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def update_category_status(category: str, entries: List[Dict[str, Any]]) -> None:
    """특정 카테고리(예: '신탁사', '온비드', '법원경매')의 수집 상태를 최신으로 갱신합니다."""
    data = load_collection_status()
    sources = data.get("sources", {})

    # 기존 해당 카테고리 항목 제거 후 최신 항목 반영
    filtered = {k: v for k, v in sources.items() if v.get("category") != category}
    for ent in entries:
        key = f"{ent['category']}::{ent['name']}"
        filtered[key] = ent

    data["sources"] = filtered
    data["last_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    save_collection_status(data)


def get_status_summary() -> Dict[str, Any]:
    """대시보드 화면 표시용 상태 요약을 반환합니다."""
    data = load_collection_status()
    sources = list(data.get("sources", {}).values())

    issues = [s for s in sources if s.get("status") in ("error", "warning")]
    ok_items = [s for s in sources if s.get("status") == "ok"]

    return {
        "last_updated": data.get("last_updated", ""),
        "total_count": len(sources),
        "ok_count": len(ok_items),
        "issue_count": len(issues),
        "issues": issues,
        "ok_items": ok_items,
        "all_items": sources,
    }
