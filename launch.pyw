"""算力计量平台（新版）—— 双击启动。程序文件在 CodexUsageMeter\\exe_build。"""
import ctypes
import os
import runpy
import sys

APP = r'C:\Users\Admin\AppData\Local\Programs\CodexUsageMeter'
ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('CodexUsageMeter.Desktop')
SRC = os.path.join(APP, 'exe_build')
sys.path[:0] = [SRC, os.path.join(APP, 'lib')]
runpy.run_path(os.path.join(SRC, 'meter.pyw'), run_name='__main__')
