"""Research reports: a bundle of Markdown, CSV and figures that carries its own inputs (ADR 0013).

``freeze`` copies what a report needs out of the database (element sets, the
download they came from, the cited papers) and fixes its time. ``build`` turns
those inputs, and nothing else, into files. Making a report and regenerating
one are the same ``build``, so the same inputs give the same files.
"""
