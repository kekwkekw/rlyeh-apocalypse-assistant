import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import cv2
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from rlyeh_assistant import touch_region as region
from rlyeh_assistant.events import EventChoice, row_layout


class RegionTests(unittest.TestCase):
    window = {'origin':[202,100],'outer':[192,62,1500,800],'pid':12,'hwnd':999}

    def test_offsets_and_reverse_drag(self):
        self.assertEqual(region.corridor(self.window,(50,100),(50,100)),(48,126,73,151))
        self.assertEqual(region.corridor(self.window,(50,100),(48,30)),(46,56,73,151))

    def test_scoped_restore_and_lost_worker(self):
        with patch.object(region,'u') as user, patch.object(region,'g'), \
             patch.object(region,'check_identity',return_value=self.window), \
             patch.object(region,'current_region') as read:
            def pid(hwnd,p):
                p._obj.value=12
            user.GetWindowThreadProcessId.side_effect=pid
            user.GetPropW.return_value=os.getpid()
            touch=region.TouchRegion(self.window)
            rect=region.corridor(self.window,(20,20),(20,20))
            read.side_effect=[None,rect,rect]
            touch.begin((20,20),(20,20))
            touch.restore()
            touch.restore()
            self.assertEqual(user.SetWindowRgn.call_count,2)
            user.SetWindowRgn.assert_called_with(999,None,True)
            read.side_effect=None
            read.return_value=rect
            self.assertFalse(region.restore_orphan(self.window,os.getpid()+1))
            self.assertTrue(region.restore_orphan(self.window,os.getpid()))
            self.assertEqual(user.SetWindowRgn.call_count,3)

    def test_foreign_region_is_never_overwritten(self):
        with patch.object(region,'u') as user,patch.object(region,'check_identity',return_value=self.window), \
             patch.object(region,'current_region',return_value=(5,10,15,20)):
            touch=region.TouchRegion(self.window)
            with self.assertRaisesRegex(RuntimeError,'touch_region_busy'):
                touch.begin((10,20),(10,20))
            user.SetWindowRgn.assert_not_called()


class HoverTests(unittest.TestCase):
    def test_scaled_and_normal_geometry_share_one_order(self):
        def draw(grow):
            im=np.full((670,1281,3),160,np.uint8)
            for y in (390,485):
                d,r = (312,37) if grow and y==390 else (300,36)
                cv2.rectangle(im,(640-d,y-r),(640+d,y+r),(40,)*3,-1)
                for x in (640-d,640+d):
                    cv2.circle(im,(x,y),r,(40,)*3,-1)
                cv2.rectangle(im,(380,y-5),(410,y+6),(250,)*3,-1)
            return im
        plain,hover=draw(False),draw(True)
        layout=SimpleNamespace(cost=lambda *_:'no_cost_badge')
        self.assertEqual(len(row_layout(hover)[0]),2)
        self.assertEqual(len(row_layout(hover)[1]),1)
        self.assertLess(EventChoice.read(hover,layout,'top',False).y,420)
        self.assertGreater(EventChoice.read(plain,layout,'bottom',False).y,450)
