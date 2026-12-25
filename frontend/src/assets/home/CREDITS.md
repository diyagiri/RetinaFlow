# Home page photos

| File | Source | Licence | Changes |
|---|---|---|---|
| `iris-4k.webp`, `iris.webp`, `iris-still.webp` | [Photo by Anastasiya Badun](https://unsplash.com/photos/a-close-up-of-an-eye-with-a-black-background-2wDxCCw83HM) on Unsplash, 4000 x 6002 pixels | [Unsplash License](https://unsplash.com/license), free to use | Cropped to the iris (3520 pixels across in `iris-4k`) and centred on the pupil. The page darkens the rim and stretches the iris as the pupil opens. |
| `holo-1.webp`, `holo-2.webp`, `holo-3.webp`, `holo-dark.webp` | Generated for this project | MIT, like the code | None |
| `retina-healthy.webp` | IDRiD, image IDRiD_139 of the grading set (grade 0, no diabetic retinopathy) | CC BY 4.0 | Cropped to a circle and resized |
| `retina-signs.webp` | IDRiD, image IDRiD_49 of the segmentation set | CC BY 4.0 | Cropped to a circle and resized |

The outlines and counts in `frontend/src/home/signs.ts` are traced from the specialist masks for IDRiD_49.
They count only the regions inside the cropped circle.

IDRiD: Porwal P. et al. Indian Diabetic Retinopathy Image Dataset (IDRiD). Data 2018, 3(3), 25.
https://doi.org/10.3390/data3030025

Font: Host Grotesk, SIL Open Font License 1.1.
