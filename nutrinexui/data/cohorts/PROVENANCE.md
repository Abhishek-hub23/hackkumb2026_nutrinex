# Real cohort provenance

Somatic mutation calls downloaded from the public cBioPortal API
(`https://www.cbioportal.org/api`), TCGA PanCancer Atlas studies,
GRCh37. Rebuild with `python scripts/build_real_cohort.py`.

- samples: 1600 (200 sampled per cancer type, seed=42)
- mutations: 602447 (median 118 per sample)
- trinucleotide context read from the GRCh37 reference FASTA: 547070 SNVs annotated, 25980 dropped on reference mismatch

| study | label | samples |
|---|---|---|
| brca_tcga_pan_can_atlas_2018 | BRCA_breast | 200 |
| ov_tcga_pan_can_atlas_2018 | OV_ovarian | 200 |
| luad_tcga_pan_can_atlas_2018 | LUAD_lung_adeno | 200 |
| lusc_tcga_pan_can_atlas_2018 | LUSC_lung_squamous | 200 |
| coadread_tcga_pan_can_atlas_2018 | COADREAD_colorectal | 200 |
| ucec_tcga_pan_can_atlas_2018 | UCEC_endometrial | 200 |
| skcm_tcga_pan_can_atlas_2018 | SKCM_melanoma | 200 |
| blca_tcga_pan_can_atlas_2018 | BLCA_bladder | 200 |
