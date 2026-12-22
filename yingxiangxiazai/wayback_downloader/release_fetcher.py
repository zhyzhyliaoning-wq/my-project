import re
import time
from datetime import datetime, timezone

import requests

WAYBACK_CONFIG_URL = (
    "https://s3-us-west-2.amazonaws.com/config.maptiles.arcgis.com/waybackconfig.json"
)

REQUIRED_KEYS = [
    "itemTitle", "itemID", "itemURL",
    "metadataLayerUrl", "metadataLayerItemID", "layerIdentifier",
]


class WaybackRelease:
    def __init__(self, releaseNum, layerIdentifier, releaseDateLabel,
                 releaseDatetime, itemURL, itemTitle, itemID,
                 metadataLayerUrl, metadataLayerItemID):
        self.releaseNum = releaseNum
        self.layerIdentifier = layerIdentifier
        self.releaseDateLabel = releaseDateLabel
        self.releaseDatetime = releaseDatetime
        self.itemURL = itemURL
        self.itemTitle = itemTitle
        self.itemID = itemID
        self.metadataLayerUrl = metadataLayerUrl
        self.metadataLayerItemID = metadataLayerItemID

    def __repr__(self):
        return f"WaybackRelease({self.layerIdentifier}, {self.releaseDateLabel})"


class ReleaseFetchError(Exception):
    pass


def fetch_releases(from_date=None, to_date=None, versions=None, proxy=None):
    raw = fetch_wayback_config(proxy=proxy)
    items = _parse_wayback_config(raw)
    items = filter_releases(items, from_date, to_date, versions)
    return items


def fetch_wayback_config(proxy=None):
    session = requests.Session()
    if proxy:
        session.proxies = {'http': proxy, 'https': proxy}

    last_error = None
    for attempt in range(3):
        try:
            resp = session.get(WAYBACK_CONFIG_URL, timeout=30)
            if resp.ok:
                return resp.json()
            last_error = f"HTTP {resp.status_code}"
        except requests.RequestException as e:
            last_error = str(e)
        if attempt < 2:
            time.sleep(2 ** attempt)
    raise ReleaseFetchError(
        f"Failed to fetch waybackconfig.json after 3 attempts: {last_error}"
    )


def _parse_wayback_config(raw_config):
    releases = []
    for key, entry in raw_config.items():
        if not key.isdigit():
            continue
        if not _is_valid_entry(entry):
            continue
        try:
            date_label, date_ts = _extract_date(entry["itemTitle"])
        except Exception:
            continue
        if not date_label or not date_ts:
            continue

        releases.append(WaybackRelease(
            releaseNum=int(key),
            layerIdentifier=entry["layerIdentifier"],
            releaseDateLabel=date_label,
            releaseDatetime=date_ts,
            itemURL=entry["itemURL"],
            itemTitle=entry["itemTitle"],
            itemID=entry["itemID"],
            metadataLayerUrl=entry["metadataLayerUrl"],
            metadataLayerItemID=entry["metadataLayerItemID"],
        ))

    releases.sort(key=lambda r: r.releaseDatetime, reverse=True)
    return releases


def _is_valid_entry(entry):
    return all(k in entry and isinstance(entry[k], str) for k in REQUIRED_KEYS)


def _extract_date(title):
    match = re.search(r'(\d{4}-\d{2}-\d{2})', title)
    if not match:
        return None, None
    date_str = match.group(1)
    dt = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    return date_str, int(dt.timestamp() * 1000)


def filter_releases(releases, from_date=None, to_date=None, versions=None):
    result = releases

    if from_date or to_date:
        result = [
            r for r in result
            if _in_date_range(r.releaseDateLabel, from_date, to_date)
        ]

    if versions:
        version_set = set(versions)
        result = [r for r in result if r.layerIdentifier in version_set]

    return result


def _in_date_range(date_str, from_date, to_date):
    if from_date and date_str < from_date:
        return False
    if to_date and date_str > to_date:
        return False
    return True
