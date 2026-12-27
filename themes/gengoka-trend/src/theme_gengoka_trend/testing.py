"""Builders for synthetic SRU responses shaped like the real dcndl output (tests only)."""

NS = (
    'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
    'xmlns:dcterms="http://purl.org/dc/terms/" xmlns:dcndl="http://ndl.go.jp/dcndl/terms/" '
    'xmlns:foaf="http://xmlns.com/foaf/0.1/"'
)


def record(
    bib: str,
    title: str,
    *,
    issued: str = "2015",
    subjects: tuple[str, ...] = ("ndc9/911.368",),
    part_titles: tuple[str, ...] = (),
    publication: str | None = None,
    language: str = "jpn",
    dates: tuple[str, ...] | None = None,
    issued_all: tuple[str, ...] | None = None,
    publishers: tuple[str, ...] = (),
) -> str:
    """One <record> shaped like the real dcndl response (admin resource, material, item).

    *subjects* takes NDC and NDLC alike (``ndc10/159``, ``ndlc/ZK26``). *dates* / *issued_all*
    replace the single ``dcterms:date`` / ``dcterms:issued`` built from *issued* (an empty tuple
    leaves the element out). *publishers* are names inside ``dcterms:publisher/foaf:Agent``.
    """
    about = f"https://ndlsearch.ndl.go.jp/books/{bib}"
    subj = "".join(
        f'<dcterms:subject rdf:resource="http://id.ndl.go.jp/class/{s}"/>' for s in subjects
    )
    parts = "".join(
        "<dcndl:partInformation><rdf:Description>"
        f"<dcterms:title>{t}</dcterms:title></rdf:Description></dcndl:partInformation>"
        for t in part_titles
    )
    pub = f"<dcndl:publicationName>{publication}</dcndl:publicationName>" if publication else ""
    date_xml = "".join(
        f"<dcterms:date>{d}</dcterms:date>" for d in ((f"{issued}.1",) if dates is None else dates)
    )
    issued_xml = "".join(
        f'<dcterms:issued rdf:datatype="http://purl.org/dc/terms/W3CDTF">{i}</dcterms:issued>'
        for i in ((issued,) if issued_all is None else issued_all)
    )
    publisher_xml = "".join(
        f"<dcterms:publisher><foaf:Agent><foaf:name>{n}</foaf:name>"
        "<dcndl:transcription>ヨミ</dcndl:transcription><dcndl:location>東京</dcndl:location>"
        "</foaf:Agent></dcterms:publisher>"
        for n in publishers
    )
    return (
        "<record><recordSchema>info:srw/schema/1/dc-v1.1</recordSchema><recordData>"
        f"<rdf:RDF {NS}>"
        f'<dcndl:BibAdminResource rdf:about="{about}"/>'
        f'<dcndl:BibResource rdf:about="{about}#material">'
        f"<dcterms:title>{title}</dcterms:title>"
        "<dcterms:creator>誰か</dcterms:creator>"
        "<dcterms:creator><foaf:Agent><foaf:name>著者の名前</foaf:name></foaf:Agent>"
        f"</dcterms:creator>{parts}{publisher_xml}"
        f"{date_xml}{issued_xml}"
        f"{subj}<dcterms:language>{language}</dcterms:language>{pub}"
        "</dcndl:BibResource>"
        f'<dcndl:BibResource rdf:about="{about}#material"/>'
        "</rdf:RDF></recordData></record>"
    )


def response(n: int, *records: str, extra: str = "") -> bytes:
    body = "".join(records)
    return (
        '<searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/"><version>1.2</version>'
        f"<numberOfRecords>{n}</numberOfRecords>{extra}<records>{body}</records>"
        "</searchRetrieveResponse>"
    ).encode()


def trends_csv(values: list[int], *, start: tuple[int, int] = (2004, 1)) -> bytes:
    """A CSV shaped like the one saved from the Google Trends screen: one row per month."""
    lines = ['"Time","言語化"']
    for i, v in enumerate(values):
        y, m = divmod(start[0] * 12 + start[1] - 1 + i, 12)
        lines.append(f'"{y}-{m + 1:02d}-01",{v}')
    return ("\n".join(lines) + "\n").encode()
