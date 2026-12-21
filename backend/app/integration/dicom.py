"""DICOM in: fundus cameras and PACS send Ophthalmic Photography objects.

build_fundus_dicom() is what a camera would produce (used by the camera simulator), and
read_fundus_dicom() is what RetinaFlow does with one it receives.
"""
from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import datetime

import numpy as np
from PIL import Image
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, generate_uid

OPHTHALMIC_PHOTO_8BIT = "1.2.840.10008.5.1.4.1.1.77.1.5.1"


@dataclass
class FundusDicom:
    patient_id: str
    patient_name: str
    laterality: str          # L | R
    sop_instance_uid: str
    study_instance_uid: str
    acquired: datetime | None
    image: Image.Image


def build_fundus_dicom(img: Image.Image, patient_id: str, patient_name: str, laterality: str,
                       study_uid: str | None = None, station: str = "SIM-FUNDUS-CAM1") -> bytes:
    rgb = np.asarray(img.convert("RGB"), dtype=np.uint8)
    now = datetime.now()
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = OPHTHALMIC_PHOTO_8BIT
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian

    ds = Dataset()
    ds.file_meta = meta
    ds.SOPClassUID = OPHTHALMIC_PHOTO_8BIT
    ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
    ds.StudyInstanceUID = study_uid or generate_uid()
    ds.SeriesInstanceUID = generate_uid()
    ds.Modality = "OP"
    ds.PatientID = patient_id
    ds.PatientName = patient_name.replace(" ", "^")
    ds.ImageLaterality = laterality
    ds.StudyDate = ds.ContentDate = now.strftime("%Y%m%d")
    ds.StudyTime = ds.ContentTime = now.strftime("%H%M%S")
    ds.AcquisitionDateTime = now.strftime("%Y%m%d%H%M%S")
    ds.Manufacturer = "RetinaFlow camera simulator"
    ds.StationName = station
    ds.StudyDescription = "Diabetic retinopathy screening"
    ds.SeriesNumber = 1
    ds.InstanceNumber = 1
    ds.SamplesPerPixel = 3
    ds.PhotometricInterpretation = "RGB"
    ds.PlanarConfiguration = 0
    ds.Rows, ds.Columns = rgb.shape[:2]
    ds.BitsAllocated = 8
    ds.BitsStored = 8
    ds.HighBit = 7
    ds.PixelRepresentation = 0
    ds.PixelData = rgb.tobytes()
    buf = io.BytesIO()
    ds.save_as(buf, enforce_file_format=True)
    return buf.getvalue()


def read_fundus_dicom(data: bytes) -> FundusDicom:
    from pydicom import dcmread

    ds = dcmread(io.BytesIO(data))
    arr = ds.pixel_array
    if arr.ndim == 2:
        arr = np.stack([arr] * 3, axis=-1)
    img = Image.fromarray(arr.astype(np.uint8))
    lat = str(getattr(ds, "ImageLaterality", "") or getattr(ds, "Laterality", "") or "R").upper()[:1]
    acquired = None
    if getattr(ds, "AcquisitionDateTime", None):
        try:
            acquired = datetime.strptime(str(ds.AcquisitionDateTime)[:14], "%Y%m%d%H%M%S")
        except ValueError:
            acquired = None
    return FundusDicom(
        patient_id=str(ds.PatientID),
        patient_name=str(ds.PatientName).replace("^", " "),
        laterality=lat if lat in ("L", "R") else "R",
        sop_instance_uid=str(ds.SOPInstanceUID),
        study_instance_uid=str(getattr(ds, "StudyInstanceUID", "")),
        acquired=acquired,
        image=img,
    )
