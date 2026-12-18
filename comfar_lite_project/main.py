"""Run the application: python main.py"""
import sys

from comfar_lite.app import main

if __name__ == "__main__":  # required: the sensitivity worker process re-imports this module
    sys.exit(main())
