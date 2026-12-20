"""Extract only names explicitly credited on the same source film."""
import re
from collections import defaultdict


def records(src, films, credits):
    movies = {}
    names = defaultdict(set)
    for sid, mid, title in films:
        x = src[sid]
        a, b, c = x["A"], x.get("B") or {}, x["C"]
        if a["title"] != title or str(a["movie_id"]) != sid:
            raise ValueError("Movie identity mismatch")
        full = (b.get("movie_title") or [""])[0].strip()
        original = full[len(title):].strip() if full.startswith(title+" ") else ""
        raw = c["title"]
        aliases = raw[len(title):].strip().split("    ") if raw.startswith(title+" ") else []
        movies[mid] = (a.get("countries") or b.get("country"), a.get("runtime") or b.get("runtime"), aliases, original, a.get("release_date") or b.get("release_date"))
    for sid, pid, name, role in credits:
        x = src[sid]
        parts = x["C"]["info"].splitlines()[0].split("主演:")
        raw = parts[0].replace("导演:", "") if role=="director" else (parts[1] if len(parts)==2 else "")
        labels = [t.strip()[len(name):].strip() for t in raw.split("/") if t.strip().startswith(name+" ")]
        for text in (x.get("B") or {}).get("intro") or []:
            labels.extend(re.findall(r"[（(]"+re.escape(name)+r"\s+([A-Za-zÀ-ž .’'-]+?)\s*饰", text))
        for label in labels:
            if re.fullmatch(r"[A-Za-zÀ-ž][A-Za-zÀ-ž .’'-]+ [A-Za-zÀ-ž'-]{2,}", label) and ".." not in label:
                names[pid].add(label)
    return movies, {pid:next(iter(v)) for pid,v in names.items() if len(v)==1}
