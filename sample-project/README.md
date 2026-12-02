# Sample culvert project

This folder is the default project folder for **Culvert → Rational Method…**.
It follows the layout in `requirements/DataInputs.md`:

```
sample-project/
  data/
    rainfall/synthetic_idf.csv   (used)
    imagery/ terrain/ soils/ landcover/ project/ catalog/   (optional, not used yet)
  output/                        (reports are written here)
  culvert-project.json           (saved workflow inputs)
```

`data/rainfall/synthetic_idf.csv` is **synthetic** test data generated from
`i = 33 · T^0.2 / (t + 10)^0.8` (in/h, t in minutes, T in years). It is *not*
NOAA Atlas 14 data and must not be used for design. For a real project, download
the NOAA Atlas 14 PFDS CSV (intensity, in/hr) for the crossing and put it in
`data/rainfall/`; the tool reads that format directly.

The worked example in the main README uses this table.
