import sys


def main():
    read = sys.stdin.readline
    write = sys.stdout.write
    M = int(read())
    S = 0
    for _ in range(M):
        a = read().split()
        b = 0
        if len(a) == 2:
            b = int(a[1])
        a = a[0]
        match a:
            case "add":
                S |= (1<<b)
            case "check":
                if S&(1<<b):
                    write("1\n")
                else:
                    write("0\n")
            case "remove":
                S &= ~(1<<b)
            case "toggle":
                S ^= (1<<b)
            case "all":
                S = 2**21-1
            case "empty":
                S = 0


main()
