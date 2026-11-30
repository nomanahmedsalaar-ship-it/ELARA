import os
import sys

# Simulate server.py's path resolution
file_path = '/home/salaar/ELARA/src/elara/api/server.py'
dirname = os.path.dirname(file_path)
print('file_path:', file_path)
print('dirname:', dirname)
result = os.path.normpath(os.path.join(dirname, '..', '..', '..', 'ui'))
print('result:', result)
print('exists:', os.path.isdir(result))
print('contents:', os.listdir(result) if os.path.isdir(result) else 'N/A')
