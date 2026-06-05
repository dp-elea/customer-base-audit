#!/usr/bin/env python3
"""
Simple script to run the data generator.
Usage: python run_generator.py
"""

if __name__ == '__main__':
    import sys
    sys.argv = ['data_generator', '--config', 'audit_config.yaml']

    from cba.data_generator import main
    main()
