import re
import sys

cmd = sys.argv[1]
print("\n".join(re.findall(r'"([^"]*)"', cmd)))
