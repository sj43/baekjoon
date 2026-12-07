import sys
data = sys.stdin.read().split()
n = int(data[0])
nums = list(map(int, data[1:n+1]))
lst = [False] * 2000001
for i in range(n):
    val = nums[i]
    lst[val+1000000] = True
output = []
for i, v in enumerate(lst):
    if v:
        output.append(i-1000000)
sys.stdout.write('\n'.join(map(str, output)) + '\n')