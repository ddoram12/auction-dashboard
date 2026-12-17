import os
import re
import json
import time
import logging
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "court_auctions_cache.json")
COURT_BASE_URL = "https://www.courtauction.go.kr/pgj/index.on?w2xPath=/pgj/ui/pgj100/PGJ151F00.xml"

# 전국 60개 지방법원·지원 개별 사건 상세 직행 코드표 (경매마당 m_code 규격)
MADANGS_COURT_CODES = {
    "서울중앙": "01", "서울동부": "02", "서울서부": "03", "서울남부": "04", "서울북부": "05",
    "의정부": "06", "고양": "07", "남양주": "61", "인천": "08", "부천": "09",
    "수원": "10", "성남": "11", "여주": "12", "평택": "13", "안산": "14", "안양": "15",
    "춘천": "16", "강릉": "17", "원주": "18", "속초": "19", "영월": "20",
    "청주": "21", "충주": "22", "제천": "23", "영동": "24",
    "대전": "25", "홍성": "26", "논산": "27", "천안": "28", "공주": "29", "서산": "30",
    "대구서부": "39", "대구": "31", "안동": "32", "경주": "33", "김천": "34", "상주": "35", "의성": "36", "영덕": "37", "포항": "38",
    "부산동부": "41", "부산서부": "42", "부산": "40", "울산": "43",
    "창원": "44", "마산": "45", "진주": "46", "통영": "47", "밀양": "48", "거창": "49",
    "광주": "50", "목포": "51", "장흥": "52", "순천": "53", "해남": "54",
    "전주": "55", "군산": "56", "정읍": "57", "남원": "58", "제주": "59",
}


def build_court_direct_url(court_name: str, case_no: str, maemul_ser: str = "1") -> str:
    """관할법원 + 사건번호(YYYY타경NNNN) + 물건번호로 개별 경매 물건 상세 페이지 직행 URL을 생성합니다."""
    if not court_name or not case_no:
        return ""
    m = re.search(r"(\d{4})\s*타경\s*(\d+)", str(case_no))
    if not m:
        return ""
    year, num = m.group(1), m.group(2).zfill(7)
    cname = str(court_name).replace(" ", "")

    code = None
    # 복합 지원명 우선 판별 (예: 대구지방법원 서부지원 -> 39, 부산지방법원 동부지원 -> 41)
    if "대구" in cname and "서부" in cname:
        code = "39"
    elif "부산" in cname and "동부" in cname:
        code = "41"
    elif "부산" in cname and "서부" in cname:
        code = "42"
    else:
        # 하위 지원명(성남, 고양, 부천 등)을 본원명(수원, 의정부, 인천 등)보다 먼저 검사
        main_courts = {"대구", "부산", "수원", "인천", "의정부", "춘천", "청주", "대전", "창원", "광주", "전주"}
        for key in sorted(MADANGS_COURT_CODES.keys(), key=len, reverse=True):
            if key in main_courts:
                continue
            if key in cname:
                code = MADANGS_COURT_CODES[key]
                break
        if not code:
            for key in main_courts:
                if key in cname:
                    code = MADANGS_COURT_CODES[key]
                    break

    if not code:
        return ""
    ser_num = re.sub(r"\D", "", str(maemul_ser or "1")) or "1"
    m_code = f"{code}{year}{num}{ser_num.zfill(3)}"
    return f"https://madangs.com/caview?m_code={m_code}"

def parse_area(area_str):
    if not area_str:
        return 0.0, 0.0
    m = re.search(r'([\d,]+(?:\.\d+)?)\s*(?:㎡|m2|m²)', str(area_str))
    if m:
        sqm = float(m.group(1).replace(',', ''))
        pyeong = round(sqm / 3.305785, 1)
        return pyeong, sqm
    m2 = re.search(r'([\d,]+(?:\.\d+)?)', str(area_str))
    if m2:
        val = float(m2.group(1).replace(',', ''))
        return round(val / 3.305785, 1), val
    return 0.0, 0.0

def fetch_court_auctions(max_pages_100b=20, max_pages_500p=10):
    import requests
    s = requests.Session()
    
    headers_nav = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7',
    }
    try:
        s.get('https://www.courtauction.go.kr/pgj/index.on?w2xPath=/pgj/ui/pgj100/PGJ151M01.xml', headers=headers_nav, timeout=10)
    except Exception as e:
        logger.error(f"Failed to initialize court auction session: {e}")
        try:
            from collection_monitor import make_entry, update_category_status
            update_category_status("법원경매", [make_entry("법원경매", "대법원 법원경매정보", 0, error=str(e))])
        except Exception:
            pass
        return []

    headers_post = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
        'Accept': 'application/json',
        'Content-Type': 'application/json;charset=UTF-8',
        'Origin': 'https://www.courtauction.go.kr',
        'Referer': 'https://www.courtauction.go.kr/pgj/index.on?w2xPath=/pgj/ui/pgj100/PGJ151M01.xml',
        'submissionid': 'sbm_selectGdsDtlSrch'
    }

    today_str = datetime.today().strftime('%Y%m%d')
    end_str = (datetime.today() + timedelta(days=14)).strftime('%Y%m%d')

    collected_dict = {}
    court_errors = []

    queries = [
        {"name": "100억이상", "aeeEvlAmtMin": "10000000000", "objctArDtsMin": "", "max_pages": max_pages_100b},
        {"name": "500평이상", "aeeEvlAmtMin": "", "objctArDtsMin": "1650", "max_pages": max_pages_500p}
    ]

    for q in queries:
        for page in range(1, q["max_pages"] + 1):
            srch_info = {
                "mvprpRletDvsCd": "00031R",
                "cortAuctnSrchCondCd": "0004601",
                "cortStDvs": "1",
                "cortOfcCd": "",
                "bidBgngYmd": today_str,
                "bidEndYmd": end_str,
                "pgmId": "PGJ151M01"
            }
            if q["aeeEvlAmtMin"]:
                srch_info["aeeEvlAmtMin"] = q["aeeEvlAmtMin"]
            if q["objctArDtsMin"]:
                srch_info["objctArDtsMin"] = q["objctArDtsMin"]

            payload = {
                "dma_pageInfo": {
                    "pageNo": str(page),
                    "pageSize": "40",
                    "totalYn": "Y" if page == 1 else "N"
                },
                "dma_srchGdsDtlSrchInfo": srch_info
            }

            try:
                r = s.post('https://www.courtauction.go.kr/pgj/pgjsearch/searchControllerMain.on',
                           headers=headers_post, json=payload, timeout=12)
                data = r.json()
                raw_items = data.get('data', {}).get('dlt_srchResult', [])
                if not raw_items:
                    break

                for raw in raw_items:
                    sa_no = raw.get("srnSaNo", "").strip()
                    if not sa_no:
                        continue
                    
                    mok_ser = raw.get("mokmulSer", "1")
                    mae_ser = raw.get("maemulSer", "1")
                    key = f"{sa_no}_{mae_ser}_{mok_ser}"
                    if key in collected_dict:
                        continue

                    court_name = raw.get("jiwonNm", "").strip() or "법원경매"
                    dept_name = raw.get("jpDeptNm", "").strip()
                    tel = raw.get("tel", "").strip()
                    addr = (raw.get("printSt", "") or raw.get("convAddr", "")).strip()
                    usage = raw.get("dspslUsgNm", "").strip() or "부동산"
                    
                    # Prices
                    try:
                        appr_won = int(raw.get("gamevalAmt", 0))
                    except:
                        appr_won = 0
                    try:
                        min_won = int(raw.get("minmaePrice", 0))
                    except:
                        min_won = 0
                    try:
                        yuchal = int(raw.get("yuchalCnt", 0))
                    except:
                        yuchal = 0

                    # Area
                    area_raw = raw.get("areaList", "") or raw.get("minArea", "")
                    pyeong, sqm = parse_area(area_raw)

                    # Date
                    mae_giil_raw = raw.get("maeGiil", "").strip()
                    if len(mae_giil_raw) == 8:
                        giil_formatted = f"{mae_giil_raw[:4]}-{mae_giil_raw[4:6]}-{mae_giil_raw[6:8]}"
                    else:
                        giil_formatted = mae_giil_raw

                    # Address tokens for sido/sigungu
                    tokens = addr.split()
                    sido_std = ""
                    sigungu_std = ""
                    if tokens:
                        s0 = tokens[0]
                        for s_candidate in ["서울", "경기", "인천", "부산", "대구", "광주", "대전", "울산", "세종", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주"]:
                            if s0.startswith(s_candidate):
                                sido_std = s_candidate
                                break
                        if not sido_std:
                            sido_std = s0[:2]
                        if len(tokens) > 1:
                            sigungu_std = tokens[1]

                    direct_detail_url = build_court_direct_url(court_name, sa_no, mae_ser) or COURT_BASE_URL
                    item = {
                        "출처": "법원경매",
                        "물건관리번호": sa_no,
                        "물건번호": str(mae_ser),
                        "물건명": f"[{court_name}] {addr} ({usage})",
                        "소재지": addr,
                        "용도/지목": usage,
                        "용도지역": raw.get("jimokList", "") or "대지/토지/건물",
                        "재산구분": "법원경매부동산",
                        "처분방식": "법원경매",
                        "면적(평)": pyeong,
                        "면적(㎡)": sqm,
                        "건물면적(㎡)": 0.0,
                        "최초입찰가(원)": f"{appr_won:,}원" if appr_won > 0 else "미정",
                        "최초입찰가_숫자": appr_won,
                        "최초입찰가_억": round(appr_won / 100_000_000, 1),
                        "최저입찰가(원)": f"{min_won:,}원" if min_won > 0 else "미정",
                        "최저입찰가_숫자": min_won,
                        "최저입찰가_억": round(min_won / 100_000_000, 1),
                        "유찰횟수": yuchal,
                        "진행상태": f"⚖️ 법원경매 진행중 (매각기일: {giil_formatted})" if giil_formatted else "⚖️ 법원경매 진행중",
                        "유효여부": True,
                        "온비드_상세링크": direct_detail_url,
                        "매물_직행링크": direct_detail_url,
                        "링크유형": "법원경매",
                        "link_type": "법원경매",
                        "관할법원": court_name,
                        "담당계": dept_name,
                        "사건번호": sa_no,
                        "신탁사": "",
                        "신탁사연락처": tel,
                        "대리금융기관": court_name,
                        "대리금융기관연락처": tel,
                        "세부진행상황": raw.get("mulBigo", "") or f"매각기일: {giil_formatted}",
                        "수의계약가능여부": "불가(법원입찰)",
                        "매각기일": giil_formatted,
                        "시도": sido_std,
                        "시군구": sigungu_std,
                        "raw_docid": raw.get("docid", ""),
                        "raw_bocd": raw.get("boCd", "")
                    }
                    collected_dict[key] = item

                logger.info(f"Court auction {q['name']} page {page}: {len(raw_items)} items fetched. Total collected: {len(collected_dict)}")
                time.sleep(0.05)
            except Exception as e:
                logger.error(f"Error fetching court auctions page {page}: {e}")
                court_errors.append(str(e))
                break

    items_list = list(collected_dict.values())
    if items_list:
        try:
            with open(CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump(items_list, f, ensure_ascii=False, indent=2)
            logger.info(f"Saved {len(items_list)} court auctions to {CACHE_FILE}")
        except Exception as e:
            logger.error(f"Failed to write court auction cache: {e}")

    try:
        from collection_monitor import make_entry, update_category_status
        err_msg = court_errors[0] if (len(items_list) == 0 and court_errors) else ""
        update_category_status("법원경매", [make_entry("법원경매", "대법원 법원경매정보", len(items_list), error=err_msg)])
    except Exception:
        pass

    return items_list

def load_court_auctions(force_refresh=False):
    if not force_refresh and os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list) and len(data) > 0:
                    return data
        except Exception as e:
            logger.warning(f"Failed to read court cache: {e}")
    return fetch_court_auctions()

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    res = fetch_court_auctions(max_pages_100b=10, max_pages_500p=5)
    print(f"Collected total {len(res)} live court auctions!")
