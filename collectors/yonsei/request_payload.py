"""Inspect browser request bodies in memory without exposing field values."""

import json
import re
from email import policy
from email.parser import BytesParser
from urllib.parse import parse_qsl
from xml.etree import ElementTree

FORM = "application/x-www-form-urlencoded"
MAX_PAYLOAD = 8192
MAX_FIELDS = 32
REVIEWED_NAMES = frozenset({
    "_menuId", "_menuNm", "_pgmId", "menuId", "sysCd", "pgmId", "dataset", "alias", "kind", "rows", "sts",
    "locale", "syy", "smtDivCd", "searchGbn", "campsBusnsCd", "subjtnb", "stuno", "xSlessyToken",
    "corseDvclsNo", "prctsCorseDvclsNo", "syySmtDivCd",
    "cmmnCd", "grpCd", "useYn", "textMode", "addAttrbuseYn", "outDS", "univCd", "faclyCd", "hy", "cdt",
    "kwdDivCd", "kwd", "allKwd", "engChg", "prnGbn", "lang", "campsDivCd", "dsNm", "level", "lv1",
    "lv2", "lv3", "sysinstDivCd", "univGbn", "findAuthGbn", "persNo", "myInfo", "encStr", "columnList", "seqno",
})
SENSITIVE_NAMES = re.compile(
    r"^(?:authorization|password|passwd|otp|cookie|(?:session|device|client)id|token|"
    r"accessToken|refreshToken|studentId|studentNo|stuno|persNo|userId|userNm|myInfo|encStr|xSlessyToken)$",
    re.IGNORECASE,
)


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs) or len(fields) > MAX_FIELDS:
        raise ValueError("duplicate_or_excess_fields")
    return fields


def nested_json(value):
    if not value.lstrip().startswith(("{", "[")):
        return value
    return json.loads(value, object_pairs_hook=unique_fields)


def exbuilder_form(pairs):
    prefix = "@d1#"
    header = unique_fields([(key, value) for key, value in pairs if not key.startswith(prefix)
                            or key in {prefix, prefix + "tp"}])
    if (header.pop("@d#", None) != prefix or "dataset" in header
            or any(key.startswith("@") and key not in {prefix, prefix + "tp"} for key in header)):
        raise ValueError("unsupported_dataset_envelope")
    alias = header.pop(prefix)
    kind = header.pop(prefix + "tp")
    columns = [(key[len(prefix):], value) for key, value in pairs
               if key.startswith(prefix) and key not in {prefix, prefix + "tp"}]
    if kind == "dm":
        rows = [unique_fields(columns)]
    elif kind == "ds":
        rows, row = [], []
        for key, value in columns:
            row.append((key, value))
            if key == "sts":
                rows.append(unique_fields(row))
                row = []
        if row or not rows:
            raise ValueError("invalid_dataset_rows")
    else:
        raise ValueError("unknown_dataset_kind")
    return {**header, "dataset": {"alias": alias, "kind": kind, "rows": rows}}


def multipart(content_type, body):
    if not content_type.isascii() or any(sep in content_type for sep in "\r\n"):
        raise ValueError("invalid_content_type")
    message = BytesParser(policy=policy.default).parsebytes(
        b"Content-Type: " + content_type.encode() + b"\r\nMIME-Version: 1.0\r\n\r\n" + body,
    )
    if message.defects or not message.is_multipart():
        raise ValueError("invalid_multipart")
    fields = []
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if part.defects or part.is_multipart() or name is None:
            raise ValueError("invalid_part")
        if part.get_filename() is not None or part.get_content_maintype() != "text":
            value = {"file": True}
        else:
            value = nested_json(part.get_payload(decode=True).decode("utf-8"))
        fields.append((name, value))
    return unique_fields(fields)


def parse_payload(content_type, body):
    mime = content_type.partition(";")[0].strip().lower()
    if len(body) > MAX_PAYLOAD:
        return "oversized", None
    if not body:
        return "empty", None
    try:
        if mime == FORM:
            pairs = parse_qsl(body.removesuffix(b"&").decode("utf-8"), keep_blank_values=True,
                              strict_parsing=True, errors="strict", max_num_fields=MAX_FIELDS)
            if any(key.startswith("@d") for key, _ in pairs):
                return "exbuilder-form", exbuilder_form(pairs)
            return "form", unique_fields([(key, nested_json(value)) for key, value in pairs])
        if mime == "application/json" or mime.endswith("+json"):
            return "json", json.loads(body.decode("utf-8"), object_pairs_hook=unique_fields)
        if mime in {"application/xml", "text/xml"} or mime.endswith("+xml"):
            xml = body.decode("utf-8")
            if re.search(r"<!\s*(?:DOCTYPE|ENTITY)", xml, re.IGNORECASE):
                return "unsafe_xml", None
            return "xml", ElementTree.fromstring(xml)
        if mime == "multipart/form-data":
            return "multipart", multipart(content_type, body)
    except (KeyError, ValueError, RecursionError, ElementTree.ParseError):
        return "invalid", None
    return "unsupported", None


def payload_shape(value, reviewed=REVIEWED_NAMES, depth=0):
    if depth == 5:
        return {"type": type(value).__name__}
    if isinstance(value, dict):
        return {"type": "object", "fields": [
            {"name": key if key in reviewed else None, **payload_shape(val, reviewed, depth + 1)}
            for key, val in list(value.items())[:MAX_FIELDS]
        ]}
    if isinstance(value, list):
        return {"type": "array", "length": len(value),
                "items": [payload_shape(item, reviewed, depth + 1) for item in value[:4]]}
    if isinstance(value, ElementTree.Element):
        return {"type": "element", "tag": value.tag if value.tag in reviewed else None,
                "attributes": [key if key in reviewed else None for key in list(value.attrib)[:MAX_FIELDS]],
                "children": [payload_shape(child, reviewed, depth + 1) for child in list(value)[:4]]}
    return {"type": "empty" if value == "" else type(value).__name__}


def sensitive_fields(value):
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            if any(SENSITIVE_NAMES.fullmatch(key) and val not in (None, "") for key, val in item.items()):
                return True
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
        elif isinstance(item, ElementTree.Element):
            if SENSITIVE_NAMES.fullmatch(item.tag) or any(SENSITIVE_NAMES.fullmatch(key) for key in item.attrib):
                return True
            pending.extend(item)
    return False
