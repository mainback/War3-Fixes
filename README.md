# War3 1.28.5 수정 모음 — 판 끝 튕김·글자 깨짐·한글 방 이름·소리 장치 전환

JNLoader로 켜는 워크래프트 3 **1.28.5.7680**에서 겪는 문제를 고치는 파일 두 개입니다.
설치 프로그램은 없습니다. 파일을 정해진 자리에 넣으면 됩니다.

| 파일 | 고치는 문제 | 넣는 자리 |
|---|---|---|
| `dzclient_api.dll` (DzAPI 튕김 수정 v5) | 판이 끝나고 로비로 돌아갈 때 튕김 · 오래 하면 채팅·설명 글자가 깨짐 · 판 끝 메뉴에서 커서 사라짐 · 배틀넷 방 이름 칸에 한글 입력 안 됨 | `War3 폴더\JNService\YDWE\plugin\warcraft3\` (원래 파일을 덮어씀) |
| `W3SoundFix.dll` (1.0.0) | War3를 켜 둔 채 소리 출력 장치를 바꾸면(USB ↔ 블루투스 등) 소리가 끊김 | `War3 폴더\JNService\Plugins\` (새로 추가) |

두 수정은 서로 상관없이 동작하므로, 필요한 것만 넣어도 됩니다.

## 다운로드

**[War3-Fixes-2026-12-20.zip](download/War3-Fixes-2026-12-20.zip)** ← 이 링크를 누른 뒤 오른쪽 위 다운로드 단추(↓)를 누르세요.

압축을 풀면 `읽어주세요.txt`(전체 안내)와 폴더 두 개가 나옵니다. 각 폴더에도 자세한 `읽어주세요.txt`가 있습니다.
파일만 따로 받으려면 [DzAPI-fix/dzclient_api.dll](DzAPI-fix/dzclient_api.dll), [W3SoundFix/W3SoundFix.dll](W3SoundFix/W3SoundFix.dll)을 받으면 됩니다.

## 넣는 법

1. War3를 끕니다.
2. `JNService\YDWE\plugin\warcraft3\dzclient_api.dll`을 다른 곳(예: 바탕 화면)에 복사해 둡니다. 되돌릴 때 씁니다.
3. 압축 안 `DzAPI 튕김 수정 v5` 폴더의 `dzclient_api.dll`을 그 자리에 덮어씁니다.
4. 압축 안 `W3SoundFix 소리 장치 전환 수정` 폴더의 `W3SoundFix.dll`을 `JNService\Plugins`에 넣습니다.
5. 다음에 JNLoader로 War3를 켤 때부터 적용됩니다.

**되돌리기**: War3를 끄고 `dzclient_api.dll`은 복사해 둔 원래 파일로 덮어쓰고, `W3SoundFix.dll`은 지웁니다. 그러면 원래 War3와 같습니다.

## 쓸 수 있는 조건

- War3 1.28.5 (메인 메뉴 오른쪽 아래 버전 1.28.5.7680)
- JNLoader(JNService)로 켜는 War3
- 지금 쓰는 `dzclient_api.dll`이 원본 1.25.3.2003(211,456 바이트)이거나 이전 v2·v3·v4 수정본일 때만 바꾸세요. 버전이 다르면 쓰지 마세요.

## 꼭 읽어 주세요

- **DzAPI 수정은 유즈맵 한 가지("불가사의한 던전 K18.03")로만 시험했습니다.** DzAPI는 여러 유즈맵이 함께 쓰는 파일이라 다른 유즈맵에도 같이 적용됩니다. 다른 유즈맵에서 화면(UI)·단축키·저장 같은 맵 기능이 이상하거나 튕기면 War3를 끄고 원래 파일로 되돌리고, 어떤 맵이었는지 이슈로 알려 주세요.
- 다음 프로그램과 같이 쓰지 마세요. 같은 자리를 고칩니다: War3-Map-Exit-Fix(.mix 파일 두 개), WC3FontAtlasFix
- 게임 파일을 바꾸거나 War3 안에서 도는 파일이라, 서버나 다른 프로그램이 문제 삼지 않는다고 장담할 수 없습니다. 이상하면 바로 되돌리세요.
- JNLoader가 DzAPI를 새 버전으로 바꾸면 DzAPI 수정은 사라집니다. 새 버전에는 v5 파일을 쓰지 마세요. `W3SoundFix.dll`은 JNLoader 업데이트가 지우지 않습니다.
- 막는 것은 위 표의 문제뿐입니다. 게임 도중 튕김처럼 다른 원인의 문제는 막지 못합니다.

## 확인한 것

PC 한 대(Windows 11)에서 확인했습니다. 다른 PC에서는 다를 수 있습니다.

- DzAPI 수정: 2026-12-12부터 v1~v5를 넣고 위 유즈맵으로 40판 넘게 했습니다. v5를 넣은 12-19~12-20에는 War3를 4번 켜서 9판을 했고 오류 보고서에 튕김이 남지 않았습니다. 고치기 전에는 긴 판이 끝나고 로비로 돌아갈 때 거의 매번 튕겼고, War3를 켜고 30분~1시간이면 글자가 깨졌습니다.
- 소리 수정: War3를 3번 켜서 5판 하는 동안 함께 돌았고, 기본 출력 장치가 USB 헤드폰에서 블루투스 헤드폰으로 바뀌었을 때 소리를 다시 연결한 기록이 1번 있습니다(실제 전환은 이 1번뿐).

자세한 원인, 고친 방법, 기록 보는 법은 각 폴더의 `읽어주세요.txt`에 있습니다.

## 저장소 구성

```
download/            압축 파일 (위 다운로드 링크)
DzAPI-fix/           dzclient_api.dll (v5) · 읽어주세요.txt · tools/ (원본 DLL에서 v5를 만드는 스크립트)
W3SoundFix/          W3SoundFix.dll · 읽어주세요.txt · src/ (C# 소스) · build.ps1 · tests/
```

- `DzAPI-fix/tools/patch_dzapi4.py`(원본 → v4)와 `patch_dzapi5.py`(v4 → v5)로 원본 `dzclient_api.dll`과 1.28.5 `Game.dll`에서 같은 v5 파일을 다시 만들 수 있습니다. 바뀐 바이트가 무엇인지는 이 스크립트에 모두 적혀 있습니다.
- `W3SoundFix/build.ps1`은 .NET Framework의 `csc`로 `src/W3SoundFix.cs`를 빌드합니다. JN 런타임(`JNService\Cirnix.JassNative.Runtime.dll`)을 참조합니다.

## 파일 확인값 (SHA256)

| 파일 | SHA256 |
|---|---|
| `dzclient_api.dll` v5 (214,016 바이트) | `F7AC8C1D6A2BE0133EA09BE4EC98C993AAE64A360F595FAF389485809328633C` |
| `W3SoundFix.dll` 1.0.0 (19,456 바이트) | `48B5381BCE03ACCC1C4B2E628AB59273495D93B61E7DC08691C7FD5F61B2705A` |

PowerShell에서 `Get-FileHash <파일>`로 확인할 수 있습니다.

## 참고한 것

- 원본 DzAPI(`dzclient_api.dll` 1.25.3.2003)는 [YDWE](https://github.com/actboy168/YDWE)의 파일입니다. 이 저장소의 파일은 그 원본의 일부 바이트를 고친 것입니다.
- 판 끝 메뉴 커서를 되돌리는 방법은 [EVSkyFall/War3-Map-Exit-Fix](https://github.com/EVSkyFall/War3-Map-Exit-Fix)(MIT)를, 글자 깨짐을 고치는 방법은 [s09289728096/WC3FontAtlasFix](https://github.com/s09289728096/WC3FontAtlasFix)(MIT)를 참고했습니다. 코드를 가져오지 않고 같은 방법을 DzAPI 안에 다시 짰습니다.
- 소리 수정은 Miles Sound System 6.1d(`Mss32.dll`)의 공개 함수만 씁니다.

## 라이선스

이 저장소의 스크립트·소스·문서는 MIT 라이선스입니다([LICENSE](LICENSE)). 원본 `dzclient_api.dll`의 권리는 YDWE에 있습니다.
