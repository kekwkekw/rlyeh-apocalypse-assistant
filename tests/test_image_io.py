import sys
from pathlib import Path
import tempfile
import unittest
import cv2
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from rlyeh_assistant.image_io import read_image,write_image


class UnicodeImageTests(unittest.TestCase):
    def test_unicode_png_and_grayscale_are_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp)/'새 폴더';directory.mkdir()
            image=np.arange(7*11*3,dtype=np.uint8).reshape(7,11,3)
            ascii_path=Path(tmp)/'ascii.png'
            # Original codec output is the reference for the same decoded pixels.
            ascii_path.write_bytes(cv2.imencode('.png',image)[1].tobytes())
            path=directory/'화면.png'
            path.write_bytes(ascii_path.read_bytes())
            self.assertTrue(np.array_equal(read_image(path),cv2.imdecode(np.frombuffer(ascii_path.read_bytes(),np.uint8),cv2.IMREAD_COLOR)))
            self.assertTrue(np.array_equal(read_image(path,cv2.IMREAD_GRAYSCALE),cv2.imdecode(np.frombuffer(ascii_path.read_bytes(),np.uint8),cv2.IMREAD_GRAYSCALE)))
            self.assertTrue(write_image(directory/'저장.png',image))
            self.assertTrue(np.array_equal(read_image(directory/'저장.png'),image))
            self.assertIsNone(read_image(directory/'없음.png'))
