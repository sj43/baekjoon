import sys


def main():
    read = sys.stdin.readline
    write = sys.stdout.write
    
    N = int(read())
    arr = list(map(int, read().split()))
    arr.sort()
    ans = 0
    cur = 0
    for i in range(len(arr)):
        cur += arr[i]
        ans += cur
    write(str(ans))    
    
main()
