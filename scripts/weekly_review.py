"""生成 Andy 本周复盘 Markdown。用法：python scripts/weekly_review.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import db, review


def main():
    db.init_db()
    result = review.save_weekly_report()
    print(result["markdown"])
    print(f"\n已保存：{result['path']}")


if __name__ == "__main__":
    main()
