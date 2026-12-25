# Home page photos

| File | Source | Licence | Changes |
|---|---|---|---|
| `iris-polar.webp`, `iris-still.webp` | Close-up of a brown eye from Wikimedia Commons, found through the [PD12M](https://huggingface.co/datasets/Spawning/PD12M) set ([original file](https://pd12m.s3.us-west-2.amazonaws.com/images/0beacb7e-5b86-56cf-8d42-8ca456b256db.jpeg)) | Public domain / CC0 | Iris cut out, camera flash removed, lighting evened, and the small areas hidden by the eyelids filled from the same iris. `iris-polar` is the same iris unrolled so the pupil can open. |
| `retina-healthy.webp` | IDRiD, image IDRiD_139 of the grading set (grade 0, no diabetic retinopathy) | CC BY 4.0 | Cropped to a circle and resized |
| `retina-signs.webp` | IDRiD, image IDRiD_49 of the segmentation set | CC BY 4.0 | Cropped to a circle and resized |

The outlines and counts in `frontend/src/home/signs.ts` are traced from the specialist masks for IDRiD_49.
They count only the regions inside the cropped circle.

IDRiD: Porwal P. et al. Indian Diabetic Retinopathy Image Dataset (IDRiD). Data 2018, 3(3), 25.
https://doi.org/10.3390/data3030025

Font: Host Grotesk, SIL Open Font License 1.1.
