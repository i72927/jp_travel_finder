"""東橫INN 47 都道府縣與分店索引管理。

內建精選熱門分店與完整 47 都道府縣架構；使用者可在 Windows 11 本機執行
`python scripts/sync_toyoko_branches.py` 直接從東橫INN官網飯店一覽
(https://www.toyoko-inn.com/hotel_list/) 抓取最新全部 300+ 分店寫入 data/toyoko_branches.json。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class ToyokoBranch:
    region: str
    prefecture: str
    name: str
    toyoko_code: str
    rakuten_hotel_no: str | None = None
    address: str = ""


ALL_47_PREFECTURES: list[str] = [
    "北海道", "青森県", "岩手県", "宮城県", "秋田県", "山形県", "福島県",
    "茨城県", "栃木県", "群馬県", "埼玉県", "千葉県", "東京都", "神奈川県",
    "新潟県", "富山県", "石川県", "福井県", "山梨県", "長野県", "岐阜県",
    "静岡県", "愛知県", "三重県", "滋賀県", "京都府", "大阪府", "兵庫県",
    "奈良県", "和歌山県", "鳥取県", "島根県", "岡山県", "広島県", "山口県",
    "徳島県", "香川県", "愛媛県", "高知県", "福岡県", "佐賀県", "長崎県",
    "熊本県", "大分県", "宮崎県", "鹿児島県", "沖縄県",
]

# 內建常用熱門旅遊分店（可直接開箱測試；執行 sync_toyoko_branches.py 可擴充至全 300+ 分店）
STARTER_BRANCHES: list[ToyokoBranch] = [
    # 北海道
    ToyokoBranch("北海道", "北海道", "東横INN札幌駅南口", "00063"),
    ToyokoBranch("北海道", "北海道", "東横INN札幌すすきの交差点", "00018"),
    ToyokoBranch("北海道", "北海道", "東横INN函館駅前朝市", "00065"),
    ToyokoBranch("北海道", "北海道", "東横INN旭川駅前一条通", "00215"),
    # 東北
    ToyokoBranch("東北", "青森県", "東横INN青森駅前", "00253"),
    ToyokoBranch("東北", "岩手県", "東横INN盛岡駅前", "00072"),
    ToyokoBranch("東北", "宮城県", "東横INN仙台駅西口中央", "00051"),
    ToyokoBranch("東北", "山形県", "東横INN山形駅西口", "00201"),
    ToyokoBranch("東北", "福島県", "東横INN福島駅東口1", "00076"),
    # 関東
    ToyokoBranch("関東", "東京都", "東横INN東京駅八重洲北口", "00269"),
    ToyokoBranch("関東", "東京都", "東横INN品川港南口天王洲アイル", "00244"),
    ToyokoBranch("関東", "東京都", "東横INN新宿歌舞伎町", "00078"),
    ToyokoBranch("関東", "東京都", "東横INNアキバ浅草橋駅東口", "00184"),
    ToyokoBranch("関東", "東京都", "東横INN上野田原町駅", "00250"),
    ToyokoBranch("関東", "東京都", "東横INN池袋北口1", "00007"),
    ToyokoBranch("関東", "神奈川県", "東横INN横浜駅西口", "00213"),
    ToyokoBranch("関東", "千葉県", "東横INN成田空港本館", "00037"),
    ToyokoBranch("関東", "埼玉県", "東横INN大宮駅東口", "00297"),
    # 中部・北陸
    ToyokoBranch("中部", "愛知県", "東横INN中部国際空港1", "00148"),
    ToyokoBranch("中部", "愛知県", "東横INN名古屋駅新幹線口", "00210"),
    ToyokoBranch("中部", "石川県", "東横INN金沢駅東口", "00058"),
    ToyokoBranch("中部", "静岡県", "東横INN静岡駅南口", "00074"),
    ToyokoBranch("中部", "長野県", "東横INN松本駅東口", "00237"),
    # 関西
    ToyokoBranch("関西", "大阪府", "東横INN大阪なんば", "00321"),
    ToyokoBranch("関西", "大阪府", "東横INN大阪心斎橋西", "00192"),
    ToyokoBranch("関西", "大阪府", "東横INN大阪梅田東", "00140"),
    ToyokoBranch("関西", "大阪府", "東横INN大阪通天閣前", "00263"),
    ToyokoBranch("関西", "京都府", "東横INN京都四条烏丸", "00053"),
    ToyokoBranch("関西", "京都府", "東横INN京都五条烏丸", "00049"),
    ToyokoBranch("関西", "京都府", "東横INN京都琵琶湖大津", "00258"),
    ToyokoBranch("関西", "兵庫県", "東横INN神戸三宮1", "00017"),
    ToyokoBranch("関西", "奈良県", "東横INN近鉄奈良駅前", "00264"),
    # 中国・四国
    ToyokoBranch("中国", "広島県", "東横INN広島駅新幹線口1", "00038"),
    ToyokoBranch("中国", "岡山県", "東横INN岡山駅西口広場", "00059"),
    ToyokoBranch("四国", "香川県", "東横INN高松兵庫町", "00105"),
    ToyokoBranch("四国", "愛媛県", "東横INN松山一番町", "00150"),
    # 九州・沖縄
    ToyokoBranch("九州", "福岡県", "東横INN博多口駅前", "00046"),
    ToyokoBranch("九州", "福岡県", "東横INN博多駅前祇園", "00120"),
    ToyokoBranch("九州", "熊本県", "東横INN熊本駅前", "00084"),
    ToyokoBranch("九州", "長崎県", "東横INN長崎駅前", "00086"),
    ToyokoBranch("九州", "鹿児島県", "東横INN鹿児島中央駅西口", "00163"),
    ToyokoBranch("沖縄", "沖縄県", "東横INN那覇おもろまち駅前", "00106"),
    ToyokoBranch("沖縄", "沖縄県", "東横INN那覇国際通り美栄橋駅", "00060"),
]


class ToyokoBranchCatalog:
    """載入並依都道府縣分類東橫INN分店。"""

    def __init__(self, json_path: str | Path = "data/toyoko_branches.json") -> None:
        self.json_path = Path(json_path)
        self.branches: list[ToyokoBranch] = self._load()

    def _load(self) -> list[ToyokoBranch]:
        if self.json_path.exists():
            try:
                raw = json.loads(self.json_path.read_text(encoding="utf-8"))
                return [ToyokoBranch(**item) for item in raw]
            except Exception:
                pass
        return list(STARTER_BRANCHES)

    def prefectures_with_branches(self) -> list[str]:
        present = {b.prefecture for b in self.branches}
        return [p for p in ALL_47_PREFECTURES if p in present]

    def by_prefecture(self, prefecture: str) -> list[ToyokoBranch]:
        return [b for b in self.branches if b.prefecture == prefecture]

    def find_by_code(self, code: str) -> ToyokoBranch | None:
        for b in self.branches:
            if b.toyoko_code == code:
                return b
        return None
