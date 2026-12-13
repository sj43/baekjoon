import sys


def main():
    read = sys.stdin.readline
    write = sys.stdout.write
    
    S = []
    for _ in range(9):
        S.append(list(map(int, read().split())))

    empty_coords = []
    for i in range(9):
        for j in range(9):
            if S[i][j] == 0:
                empty_coords.append((i, j))
        
    def box_ok(i, j, num):
        top, left = (i // 3) * 3, (j // 3) * 3  # 상자의 왼쪽 위 칸
        for r in range(top, top + 3):
            for c in range(left, left + 3):
                if S[r][c] == num:
                    return False
        return True
    
    def row_ok(i, num):
        for k in range(9):
            if S[i][k] == num:
                return False
        return True
    
    def col_ok(j, num):
        for k in range(9):
            if S[k][j] == num:
                return False
        return True
    
    def backtrack(k):
        if k == len(empty_coords):
            write('\n'.join(' '.join(map(str, row)) for row in S))
            sys.exit(0)
        i, j = empty_coords[k]
        for num in range(1, 10):
            if row_ok(i, num) and col_ok(j, num) and box_ok(i, j, num):
                S[i][j] = num
                backtrack(k+1)
                S[i][j] = 0
                
    backtrack(0)
    
main()
