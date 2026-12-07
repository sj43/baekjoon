# import sys
# input = sys.stdin.readline
while(True):
    lst = list(map(int, input().split()))
    if (lst[0]==0 and lst[1]==0 and lst[2]==0):
        exit(0)
    lst.sort()
    a, b, c = lst
    if a*a + b*b == c*c:
        print("right")
    else:
        print("wrong")