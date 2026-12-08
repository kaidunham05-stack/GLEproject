# Sample culvert project

Used by **Culvert → Rational Method…** when the application folder has no
`data/rainfall/` yet, so the tool can be tried without downloads.

```
sample-project/
  data/rainfall/synthetic_idf.csv   (synthetic intensity table)
  data/rainfall/intensity_in_per_hr.csv, depth_in.csv   (NOAA Atlas 14, downtown Madison)
  output/                           (reports; ignored by Git)
  culvert-project.json              (saved inputs; ignored by Git)
```

Reference tables come from the application's `reference/` folder.

`data/rainfall/synthetic_idf.csv` is **synthetic** test data generated from
`i = 33 · T^0.2 / (t + 10)^0.8` (in/h, t in minutes, T in years). It is *not*
NOAA Atlas 14 data and must not be used for design. For another site, press
**Get NOAA rainfall for this site** in step 5, which saves to the application's
`data/rainfall/`.

The worked example in the main README uses this table.
