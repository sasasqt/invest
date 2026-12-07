"""Standard library newline-control comparison. No repository imports."""
import csv
import io
import json

rows = [("instrument", "value"), ("A\r\nQ", "2.50"), ("A\nQ", "4.25")]
wire = io.StringIO(newline="")
csv.writer(wire, lineterminator="\n").writerows(rows)
encoded = wire.getvalue().encode("utf-8")

def read(newline):
    with io.TextIOWrapper(io.BytesIO(encoded), encoding="utf-8", newline=newline) as stream:
        return list(csv.reader(stream))[1:]

translated = read(None)
literal = read("")
assert translated[0][0] == translated[1][0]
assert literal[0][0] != literal[1][0]
print(json.dumps({"scope": "stdlib, synthetic; no bundle reader or CLI invoked",
                  "universal_newlines": translated, "literal_newlines": literal}, indent=2))
