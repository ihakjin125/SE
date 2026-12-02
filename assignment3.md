# 과제 3: 설계 (Design)

**프로젝트:** 작업 묶음 및 재사용 예측 기반 개인화 PC 자원 관리 제어기  
**작성자:** 22212050 컴퓨터공학전공 이학진

> 제출본은 과제 1·2를 1부·2부로 포함한 통합 문서(`report/report_1_2_3.md`)이며, 이 파일은 그중 3부만 옮긴 것이다. 본문의 '1부'·'2부'는 과제 1·2를 가리킨다.

과제 3은 과제 2의 요구사항 37개(SRS)를 구현 가능한 해결 형태로 변환한다. 상위 설계는 강의의 아키텍처 구축 절차 4단계와 아키텍처 모델 5종을, 하위 설계는 모듈·자료구조·알고리즘 설계를 적용하며, 산출물은 과제 1 WBS 2.3(모듈·데이터·상태별 정책 설계)에 해당한다.

과제 1·2에서 정의한 번호는 다음과 같이 이어받으며, 번호가 나오면 해당 부의 표에서 찾을 수 있다.

| 이어지는 번호 | 처음 정의 | 이어받는 곳 |
| --- | --- | --- |
| 기능 F-01~F-08, WBS | 1부 5단계·6단계 | 2부 2.1, 3부 2.5.4 추적표 |
| 요구사항 FR-xx, NFR-xx | 2부 3장 | 3부 2.2, 2.5.4 추적표, 유닛 설계 |
| 구성 요소 C-xx, 유닛 U-xx | 3부 2.4.2, 3장 | 3부 2.5.4 추적표 |


## 1. 아키텍처 설계란?

### 1.1 소프트웨어 설계와 아키텍처

소프트웨어 설계는 요구사항 명세서(SRS)를 프로그래머가 코딩·구현에 직접 사용할 수 있는 형태로 변환하는 과정이다. 요구사항이 ‘무엇을’ 다룬다면 설계는 ‘어떻게’를 다루며, 관심을 문제 영역에서 해결 영역으로 옮기는 첫 단계이다. 또한 설계는 품질이 만들어지고 평가되는 곳이다.

아키텍처는 다음 네 가지로 정의되는 소프트웨어의 전체 구조이다. 세부 내용보다 중요한 부분만 다루며, 구성 요소(서브시스템)가 인터페이스를 통해 어떻게 상호작용하는지를 정의한다.

| 아키텍처 정의 요소 | 본 시스템에서의 내용 | 설계 위치 |
| --- | --- | --- |
| 구성 요소 | 자원 수집기, 대상 레지스트리, Edge 확장, 연결 브리지, 정책 엔진, 조치 실행기, 재사용 예측기, 이력 저장소, 관리 화면 (C-01\~C-09) | 2.4.2 |
| 구성 요소 사이의 관계 | 계층 간 호출, 제어 루프의 데이터 흐름, 공유 저장소 접근 | 2.4.1, 2.4.3 |
| 구성 요소와 주변 환경의 관계 | Windows API, Edge 브라우저, 관리 대상 프로그램, 사용자 (과제 1 문맥도의 외부 요소) | 2.4.4 |
| 협력 및 조립 방법 | 인터페이스·메시지 규약, 실행 시나리오(시퀀스) | 2.4.4, 2.4.7 |

### 1.2 설계의 종류와 본 문서의 범위

| 구분 | 설계 항목 | 본 문서의 산출물 |
| --- | --- | --- |
| 상위 설계(예비 설계) | 아키텍처(구조) 설계 | 아키텍처 모델 선정, 계층 구성도, 단계적 분해 구조, 구성 요소 정의 |
|  | 데이터 설계 | 로컬 SQLite 테이블 설계 |
|  | 인터페이스 정의 | 구성 요소 간 데이터 객체, Edge 메시지 규약 |
|  | 사용자 인터페이스 설계 | 주요 화면 3종의 구성과 MVC 분리 |
| 하위 설계 | 모듈 설계 | 유닛 U-01\~U-05의 책임·인터페이스 |
|  | 자료구조 설계 | 유닛별 클래스·변수 정의 |
|  | 알고리즘 설계 | 유닛별 처리 절차(pseudo-code), 예외 처리 |

### 1.3 본 설계에 적용한 설계 개념

| 설계 개념 | 강의 정의 | 본 설계에서의 적용 |
| --- | --- | --- |
| 추상화 | 목적과 관련된 필수 정보만 추출하고 세부 사항을 생략 | 앱·탭을 공통 `Target`으로, 작업 집합 줄이기·우선순위 변경·탭 내용 내리기를 공통 `Action`으로 추상화 |
| 단계적 분해 | 기능을 점점 작은 단위로 나누어 구체화(하향식) | 시스템 → 서브시스템 4개 → 구성 요소 9개 → 유닛 5개 (2.4.1) |
| 모듈화 | 독립적으로 동작·컴파일 가능한 모듈로 분할 | 수집·연결·정책·실행·예측·저장·화면을 별도 패키지로 분리하고 각각 단위 시험 |
| 정보 은닉 | 변경 가능성이 큰 설계 결정을 나머지 시스템에서 숨김 | Windows API 호출은 조치 실행기 내부에, 학습 알고리즘은 예측기 내부에, 메시지 형식은 브리지 내부에만 둠 |
| 캡슐화와 정보 은닉 | 캡슐화는 안과 밖의 경계를 긋는 언어 기능, 정보 은닉은 설계 결정을 숨겨 의도치 않은 결합을 막는 설계 원칙 | 각 구성 요소는 클래스로 캡슐화하고(2.4.7 클래스 다이어그램), 내부 자료(우선순위 장부·학습 계수 등)는 공개 오퍼레이션으로만 접근 |
| 하향식 / 상향식 | 전체에서 부분으로 / 부분에서 전체로 | 구조는 하향식으로 분해하고, 불확실한 Windows·Edge API는 WBS 2.1·2.2에서 상향식으로 먼저 검증 |

### 1.4 좋은 설계의 조건

강의에서 제시한 조건 5가지를 본 설계의 목표로 삼고, 2.5절에서 충족 여부를 점검한다.

1. 요구 분석 명세서의 내용을 설계서에 모두 포함해야 한다.
2. 유지보수가 용이하도록 추적이 가능해야 한다.
3. 변화에 쉽게 적응할 수 있어야 한다.
4. 시스템 변경으로 인한 영향이 최소화되도록 국지적이어야 한다.
5. 설계서는 읽기 쉽고 이해하기 쉽게 작성해야 한다.

강의의 "좋은 설계의 특성(Characteristics of Good Design)" 5가지도 함께 목표로 삼았다.

| 좋은 설계의 특성 | 본 설계에서의 반영 |
| --- | --- |
| 계층적 구조를 가진다 | 표현 → 응용 제어 → 서비스 → 데이터·플랫폼 접근의 4계층 (2.4.1, 그림 3-1) |
| 모듈화되어 있다 | 구성 요소 9개를 독립 패키지로 나누고, 구현 핵심은 유닛 5개로 상세 설계 (3장) |
| 데이터와 절차를 구분해 표현한다 | 데이터 설계(2.4.5)와 알고리즘 설계(3장 각 유닛의 의사코드)를 분리 |
| 모듈이 독립적인 기능을 가진다 | 구성 요소마다 단일 목적의 책임 하나 (2.4.2), 기능적 응집 (2.5.1) |
| 모듈 간·외부 환경과의 인터페이스 복잡도를 줄인다 | 데이터 객체만 주고받는 인터페이스(2.4.4), Windows·Edge 접근은 C-06·C-04 두 경로로 한정 |

### 1.5 적용한 설계 방법 (Software Design Methods)

강의의 설계 방법 4가지를 시스템의 성격에 맞게 다음과 같이 적용하였다. 구조적 설계와 객체지향 설계를 함께 사용하여, 처리 흐름은 자료흐름도로, 구성 요소와 협력은 객체 모델로 나타냈다.

| 설계 방법 | 강의 정의 | 본 설계에서의 적용 | 산출물 |
| --- | --- | --- | --- |
| 구조적 설계 (Structured Design) | 시스템 배경도를 정점으로 자료흐름도(DFD)를 하향식으로 분석하고 구조도로 문서화 | 과제 1 문맥도(배경도) → 제어 루프 자료흐름도 → 모듈 구조도 | 그림 1-1, 그림 3-2, 그림 3-6 (2.4.3, 2.4.9) |
| 객체지향 설계 (Object-Oriented) | 실세계 객체와 대응되는 객체 모델을 설계, 메시지로 협력 | 앱·탭을 `Target` 객체로, 구성 요소를 클래스로 설계하고 유스케이스·클래스·시퀀스 다이어그램 작성 | 그림 3-3~3-5 (2.4.7) |
| 실시간 (Real-Time) | 시간 제약 안에서 반응 | 2초 수집·10초 판단의 주기 제어 루프, 상태 머신으로 자원 상태 전이 (U-03) | 2.4.3, 3.3 |
| 분산·병렬 (Distributed/Parallel) | 여러 프로세스·스레드에 기능 분산 | Edge 확장 ↔ 데스크톱 앱의 클라이언트-서버 구조, UI·수집·제어·저장·학습 스레드 분리 | 2.4.8, 3.2 |

## 2. 아키텍처 설계 구성

본 시스템은 **계층 모델**을 골격으로, 제어 관계는 **데이터 흐름 모델**(pipe and filter), 저장은 **데이터 중심형 모델**, 브라우저 연동은 **클라이언트-서버 모델**, 화면은 **MVC 모델**로 구성한다. 설계는 강의의 아키텍처 구축 절차를 따른다.

### 2.1 설계 절차와 방법

| 단계 | 강의의 구축 절차 | 본 문서에서 수행한 내용 | 절 |
| --- | --- | --- | --- |
| 1 | 요구사항 분석 | 과제 2의 FR·NFR 중 구조를 결정하는 요구사항 선별 | 2.2 |
| 2 | 아키텍처 분석 | 아키텍처 모델 5종의 적합성 비교·선정 | 2.3 |
| 3 | 아키텍처 설계 | 단계적 분해, 구성 요소·인터페이스·데이터·UI 설계, 객체지향 모델 | 2.4 |
| 4 | 검증 및 승인 | 응집도·결합도 평가, 좋은 설계 조건 점검, 산출물 일관성·추적성 점검 | 2.5 |

설계 방법은 강의의 두 방법을 역할에 따라 함께 쓴다. 자원 상태가 수집에서 조치까지 흐르는 제어 루프는 구조적 설계(자료흐름 중심)로 분석하고, 구성 요소와 유닛의 내부 구조는 객체지향 설계(유스케이스·클래스·시퀀스·상태)로 표현한다.

### 2.2 \[1단계\] 요구사항 분석: 구조를 결정하는 요구사항

기능 요구사항은 대부분 한 구성 요소 안에서 해결되지만, 아래 요구사항은 여러 구성 요소의 배치와 관계를 제약하므로 아키텍처 수준에서 다룬다.

| 요구사항 | 구조에 주는 영향 | 아키텍처 결정 |
| --- | --- | --- |
| NFR-03, FR-09, FR-11 보호 우선 | 어떤 경로로도 보호 대상에 제한 명령이 나가면 안 됨 | 모든 조치는 조치 실행기(C-06) 한 곳에서만 나가고, 실행 직전 보호 재검사(이중 검사) |
| NFR-06, FR-18 미지원·권한 거부 생략 | 브라우저 프로세스·시스템 프로세스 제외 | 대상 레지스트리(C-02)가 제어 불가 대상을 분류하고 실행기는 오류를 결과로 반환 |
| NFR-01, NFR-02 자체 CPU 3%·RAM 250MB | 주기 작업과 학습이 화면을 느리게 하면 안 됨 | 수집·판단·학습을 별도 스레드로 분리, 학습은 낮은 우선순위로 따로 측정 |
| NFR-04 개인정보 | 페이지 본문·입력 수집 금지, 로컬 저장 | 확장은 탭 메타데이터만 전송, 저장소는 로컬 SQLite 하나로 한정 |
| NFR-05, FR-04 Edge 연동 | 데스크톱 앱과 브라우저는 서로 다른 프로세스 | 확장(클라이언트)과 앱(서버)을 Native Messaging 호스트로 연결 |
| FR-12, FR-13\~FR-17 주기 평가·상태별 조치 | 수집→판단→실행→측정이 반복되는 폐회로 | 데이터 흐름 모델로 단계를 필터로 분리 |
| FR-20\~FR-25 예측·개인화, FR-25 고정 규칙 대체 | 모델 유무와 관계없이 정책은 동작해야 함 | 예측기를 정책 엔진과 분리하고 동일한 인터페이스로 모델/고정 규칙을 교체 |
| FR-29, NFR-07 A·B·C 비교 | 같은 코드로 세 방식 실행 | 정책 엔진의 실행 모드(A 관찰만·B 고정·C 개인화)를 설정값으로 전환 |
| FR-07, FR-26\~FR-30 화면·이력·비교 | 같은 데이터를 여러 화면에 표시 | 공유 저장소 + MVC 분리 |

### 2.3 \[2단계\] 아키텍처 분석: 아키텍처 모델 선정

강의의 아키텍처 모델 분류(기능의 분할과 배치 4종, 제어 관계 1종)를 본 시스템에 대입해 비교하였다. 하나의 모델만으로는 요구사항을 모두 만족할 수 없어, 서로 다른 위치에 다섯 모델을 모두 적용한다.

| 분류 | 아키텍처 모델 | 강의의 특징 | 적용 위치 | 선정 이유 | 주의점·대응 |
| --- | --- | --- | --- | --- | --- |
| 기능의 분할과 배치 | 계층 모델 | 기능을 계층으로 나누고 하위 계층이 상위 계층에 서비스 제공 | 데스크톱 앱 전체 골격 (표현/응용 제어/서비스/데이터·플랫폼 접근) | OS·브라우저 변경을 하위 계층에 가둠 유지보수 용이 | 상위→하위 한 방향 호출만 허용, 역방향은 결과 반환으로만 |
|  | 데이터 중심형 모델 | 주요 데이터를 repository에서 중앙 관리 | 이력 저장소(C-08)를 수집·예측·화면·비교가 공유 | 같은 사용 이력을 학습(F-06)과 비교(F-08)가 함께 사용 | SQLite 단일 기록 스레드로 동시 쓰기 충돌 방지 |
|  | 클라이언트-서버 모델 | 데이터·처리를 클라이언트와 서버에 분할 | Edge 확장(클라이언트) ↔ 데스크톱 앱(서버) | 탭 정보는 확장만 알 수 있고 판단은 앱에서 일원화 | 네트워크가 아닌 한 PC 안의 프로세스 간 통신. 연결 끊김 시 탭 제어만 중단(FR-18) |
|  | MVC 모델 | 모델·뷰·컨트롤러 분리로 UI 변경이 모델에 영향을 주지 않음 | 관리 화면(C-09) | 같은 상태를 실시간·설정·비교 등 여러 뷰로 표시 | 클래스 수 증가는 화면 3종으로 한정해 관리 |
| 제어 관계 | 데이터 흐름 모델 (pipe and filter) | 필터가 데이터 스트림을 변환하고 파이프가 다음 필터에 연결 | 자원 관리 제어 루프 (수집→식별→예측→판단→실행→기록) | 단계별 입·출력이 명확해 필터마다 단위 시험 가능. B·C 비교 시 예측 필터만 교체 | 기록→학습의 피드백은 실시간 파이프가 아닌 저장소를 거쳐 비동기로 수행 |

### 2.4 \[3단계\] 아키텍처 설계

#### 2.4.1 단계적 분해와 계층 구성

시스템을 하향식으로 나누면 서브시스템 4개, 구성 요소 9개가 되고, 구성 요소는 다시 계층 모델의 4개 계층에 배치된다.

| 서브시스템 | 구성 요소 | 과제 1 기능 | 과제 1 LOC 모듈 |
| --- | --- | --- | --- |
| SS-1 관찰 | C-01 자원 수집기, C-02 대상 레지스트리 | F-01, F-02 | 자원·전면 창 수집 및 식별 |
| SS-2 브라우저 연동 | C-03 Edge 확장, C-04 연결 브리지 | F-02, F-04 | Edge 확장·메시지 연결 |
| SS-3 관리 제어 | C-05 정책 엔진, C-06 조치 실행기, C-07 재사용 예측기 | F-03\~F-06 | 묶음·보호·RAM/CPU 제어·복구, 예측 학습·개인화 갱신 |
| SS-4 기록·표시 | C-08 이력 저장소, C-09 관리 화면 | F-06\~F-08 | 사용 이력·로컬 저장, 화면·결과 표시, 설정·시작·설치 연결 |

![그림 3-1. 계층 구성도 (4계층, 구성 요소 9개)](report/figures/layers.png)

호출은 위 계층에서 아래 계층으로만 향하며, Windows와 Edge에 제어를 가하는 경로는 C-06에서 시작하는 두 갈래(직접 / C-04 경유)뿐이다. C-08에는 모든 구성 요소가 기록하지만 그림에는 대표 경로 하나만 표시하였다.

#### 2.4.2 구성 요소 정의

| ID | 구성 요소 | 계층 | 책임 (단일 목적) | 제공 인터페이스 | 상세 설계 |
| --- | --- | --- | --- | --- | --- |
| C-01 | 자원 수집기 | 서비스 | 2초마다 전체·프로세스별 CPU·메모리와 전면 창을 측정해 `Snapshot` 생성 | `collect() -> Snapshot` | U-01 |
| C-02 | 대상 레지스트리 | 서비스 | 프로세스와 탭을 `Target`으로 통합·식별(PID+시작 시각), 신규 대상 보호, 제어 불가 분류 | `update(snapshot, tabs)`, `targets()` | U-01 |
| C-03 | Edge 확장 | (브라우저 내부) | 탭 목록·활성화 이벤트 보고, 탭 내용 내리기 명령 수행 | Native Messaging 메시지 | U-02 |
| C-04 | 연결 브리지 | 서비스 | 확장과 앱 사이 메시지 중계·연결 상태 관리 | `send(cmd) -> Result`, `tabs()`, `is_connected()` | U-02 |
| C-05 | 정책 엔진 | 응용 제어 | 자원 상태 판단, 보호 검사, 후보 선정·빈도 제한으로 조치 결정 | `evaluate(ctx) -> list[Decision]` | U-03 |
| C-06 | 조치 실행기 | 서비스 | 결정된 조치를 Windows API·브리지로 실행하고 효과 측정·복구 | `execute(decision) -> ActionResult`, `restore_all()` | U-04 |
| C-07 | 재사용 예측기 | 응용 제어 | 5분 내 재사용 확률 예측, 라벨 생성·학습·개인화 갱신 | `predict(targets) -> dict`, `retrain()` | U-05 |
| C-08 | 이력 저장소 | 데이터 접근 | 설정·사용 이벤트·조치·효과·모델·시험 기록의 저장·조회·초기화 | Repository 클래스들 | (데이터 설계 2.4.5) |
| C-09 | 관리 화면 | 표현 | 실시간 상태·묶음 설정·이력·비교 대시보드 표시, 사용자 명령 전달 | Qt 화면 + 컨트롤러 | (UI 설계 2.4.6) |

#### 2.4.3 제어 관계: 데이터 흐름 모델

제어 루프는 6개 필터가 파이프로 연결된 구조이다. 그림 3-2는 이를 구조적 설계의 자료흐름도(DFD) 표기로 나타낸 것으로, 원은 처리(필터), 사각형은 외부 개체, D1은 자료 저장소, 화살표는 자료 흐름(파이프)이다. 수집은 2초, 판단 이후는 10초 또는 묶음 전환 시 실행되며, 기록은 저장소를 거쳐 학습으로 되돌아가 다음 예측에 반영된다.

![그림 3-2. 자료흐름도(DFD): 처리 6개(원)·외부 개체(사각형)·자료 저장소(D1)와 학습 피드백](report/figures/flow.png)

필터는 앞 필터의 출력만 입력으로 받으므로 각각 단독으로 시험할 수 있고, B·C 비교 시에는 F3의 출력만 바뀐다.

| 필터 | 구성 요소 | 입력 | 출력 | 주기 |
| --- | --- | --- | --- | --- |
| F1 수집 | C-01 | Windows 자원 정보 | `Snapshot` | 2초 |
| F2 식별 | C-02 | `Snapshot`, 탭 목록(C-04), 보호 설정 | `list[Target]` (보호·비활성 시간 포함) | 2초 |
| F3 예측 | C-07 | `list[Target]`, 사용 이력 | 대상별 재사용 확률 p | 10초·묶음 전환 |
| F4 판단 | C-05 | 대상 목록, p, 자원 상태 | `list[Decision]` (없으면 빈 목록) | 10초·묶음 전환 |
| F5 실행 | C-06 | `Decision` | `ActionResult` | 결정 시 |
| F6 기록 | C-08 | `ActionResult`, 사용 이벤트, 복귀 관찰 | 저장된 이력 → 학습 데이터 | 상시 |

#### 2.4.4 인터페이스 정의

구성 요소는 데이터 객체(매개변수)만 주고받는 **데이터 결합**을 원칙으로 한다. 전역 변수(공통 결합)와 동작을 바꾸는 제어 플래그(제어 결합)는 사용하지 않는다.

| ID | 호출 → 제공 | 인터페이스 | 주고받는 데이터 |
| --- | --- | --- | --- |
| I-01 | 제어 루프 → C-01 | `collect()` | `Snapshot(ts, cpu_pct, mem_pct, avail_mb, procs, fg_pid)` |
| I-02 | C-02 → C-04 | `tabs()`, 탭 이벤트 콜백 | `TabInfo(tab_id, window_id, host, active, audible, pinned, discarded, last_accessed)` |
| I-03 | C-05·C-07 → C-02 | `targets()` | `Target(key, kind, pid, create_time, tab_id, protection, idle_s, ws_bytes, cpu_pct)` |
| I-04 | C-05 → C-07 | `predict(targets)` | `{target_key: p}` 와 `mode`(MODEL / FALLBACK) |
| I-05 | C-05 → C-06 | `execute(decision)` | `Decision(kind, target, reason, state, p)` → `ActionResult(status, before, after, error)` |
| I-06 | C-06 → C-04 | `send(DiscardCommand)` | `{req_id, tab_id}` → `{req_id, ok, error}` |
| I-07 | 각 구성 요소 → C-08 | `record_*()`, `query_*()` | 저장 레코드 (2.4.5) |
| I-08 | C-09 → C-05·C-08 | `start()`, `stop()`, `set_protection()`, `switch_bundle()` | 사용자 명령 |

외부 환경과의 인터페이스는 다음과 같다.

| 외부 요소 | 연결 구성 요소 | 사용 수단 |
| --- | --- | --- |
| Windows | C-01 | psutil (CPU·메모리·프로세스), `GetForegroundWindow`·`GetWindowThreadProcessId` |
| Windows | C-06 | `OpenProcess`, `EmptyWorkingSet`(psapi), `SetPriorityClass`(psutil `nice`) |
| Edge | C-03 | `chrome.tabs.query`, `onActivated`·`onUpdated`·`onRemoved`, `chrome.tabs.discard` |
| C-03 ↔ C-04 | — | Native Messaging: 표준 입출력, 4바이트 길이 + UTF-8 JSON |
| C-04 ↔ 데스크톱 앱 | — | 로컬 named pipe `\\.\pipe\pcrm` (같은 사용자 계정만 접근) |

#### 2.4.5 데이터 설계

모든 기록은 로컬 SQLite 파일 하나에 저장하며(데이터 중심형 모델), 탭은 제목·본문 없이 호스트 이름만 저장한다(NFR-04). `target_key`는 앱은 실행 파일 이름, 탭은 호스트로 만들어 세션이 바뀌어도 개인화 이력이 이어지게 한다.

| 테이블 | 주요 열 | 사용 요구사항 |
| --- | --- | --- |
| `targets` | target\_key(PK), kind(app/tab), display\_name, protection(PROTECTED/ALLOWED), first\_seen | FR-08, FR-09 |
| `bundles`, `bundle_members` | bundle\_id, name / bundle\_id, target\_key | FR-07, FR-10 |
| `resource_samples` | ts, cpu\_pct, mem\_pct, avail\_mb, mem\_state, cpu\_state | FR-01, FR-30 |
| `usage_events` | ts, target\_key, event(ACTIVATE/DEACTIVATE/CREATE/REMOVE) | FR-20, FR-23 |
| `actions` | action\_id, ts, run\_id, target\_key, kind(TRIM\_WS/LOWER\_PRIO/RESTORE\_PRIO/DISCARD\_TAB), state, reason, p\_reuse, status, before, after | FR-19, FR-27, FR-28 |
| `action_effects` | action\_id, offset\_s(10/60/300), ws\_bytes | FR-19 재증가 |
| `returns` | action\_id, returned\_at, latency\_ms, within\_30s | FR-19, FR-24 |
| `samples` | sample\_id, ts, target\_key, features(JSON), label(NULL→0/1) | FR-20, FR-23 |
| `model_versions` | version, trained\_at, n\_samples, precision, recall, f1, mode | FR-24, FR-25 |
| `runs` | run\_id, mode(A/B/C), scenario, started, ended | FR-29, NFR-07 |

#### 2.4.6 사용자 인터페이스 설계 (MVC)

| 화면 | 뷰 구성 | 컨트롤러 동작 | 요구사항 |
| --- | --- | --- | --- |
| 실시간 상태 | CPU·메모리 그래프, 현재 상태(평상시/부담 증가/자원 부족), 대상 목록(앱·탭 구분, 보호 아이콘), 최근 조치와 이유 | 관리 시작·중지, 대상별 보호/허용 전환 | FR-05, FR-26, FR-27 |
| 묶음 설정 | 묶음 목록, 구성원 편집, 신규 대상(보호 중) 알림 | 묶음 생성·수정·삭제·적용, 이력 초기화 | FR-07\~FR-10, NFR-04 |
| 기록·비교 대시보드 | 조치·오류 이력표, A·B·C 시험별 자원 그래프·복귀 지연·조치 횟수·예측 지표 | 시험 시작(모드 선택)·종료, 기간 필터 | FR-28\~FR-30 |

모델은 엔진 상태를 담는 `AppState`(Qt 시그널로 변경 통지)와 C-08 조회 결과이며, 뷰는 값을 표시만 하고 제어 루프를 직접 호출하지 않는다. 따라서 화면을 바꿔도 정책·실행 코드는 영향을 받지 않는다.

#### 2.4.7 객체지향 설계: 유스케이스·클래스·시퀀스

강의의 객체지향 설계 절차에 따라 기능 모델(유스케이스), 구조 모델(클래스), 행위 모델(시퀀스)을 작성하였다.

![그림 3-3. 유스케이스 다이어그램](report/figures/usecase.png)

구조 모델은 구성 요소 9개 중 제어 루프의 핵심 클래스와, 클래스 사이에 주고받는 데이터 객체(노란색)로 나타낸다. 실선 화살표는 생성·포함, 점선 화살표는 오퍼레이션 호출(의존)이다.

![그림 3-4. 클래스 다이어그램 (핵심 클래스와 데이터 객체)](report/figures/classes.png)

대표 시나리오 UC-07(메모리 75% 이상이 연속 2회 관찰된 뒤 허용 탭 하나를 내리는 경우)의 시퀀스는 그림 3-5와 같다. 실행 직전 C-06이 C-02에 보호·존재 여부를 다시 확인하는 것(8번)이 이중 보호 검사(NFR-03)이다.

![그림 3-5. UC-07 조치 평가·실행 시퀀스 다이어그램](report/figures/seq.png)

유스케이스마다 하나의 시퀀스를 대응시켰다. 시퀀스의 메시지는 그림 3-4의 클래스 오퍼레이션이다.

| 유스케이스 | 액터 | 요구사항 | 시퀀스 (메시지 순서) |
| --- | --- | --- | --- |
| UC-01 작업 묶음 관리 | 사용자 | FR-07, FR-10 | 사용자 → C-09 묶음 저장 → C-08 저장 → C-05 `on_bundle_switch()` → 즉시 재평가 |
| UC-02 보호·허용 지정 | 사용자 | FR-08, FR-09 | 사용자 → C-09 체크 → C-02 `set_protection()` → C-08 저장 → (보호 전환 시) C-06 `restore_all()` 대상 복구 |
| UC-03 관리 시작·중지 | 사용자 | FR-17, FR-27 | 사용자 → C-09 → C-05 모드 설정 / 중지 시 C-05 `on_stop()` → C-06 `restore_all()` |
| UC-04 이력·비교 조회 | 사용자 | FR-28~30 | 사용자 → C-09 → C-08 조회(조치·복귀·시험별 지표) → C-09 표·그래프 표시 |
| UC-05 자원 상태 수집 | 타이머, Windows | FR-01~03, FR-06 | 타이머 → C-01 `collect()` → Windows API → `Snapshot` → C-02 `update()` |
| UC-06 탭 상태 보고 | Edge | FR-04, FR-05, FR-18 | Edge(C-03) 탭 이벤트 → C-04 → C-02 `update(snapshot, tabs)` |
| UC-07 조치 평가·실행 | 타이머 | FR-11~17, FR-22 | 그림 3-5 |
| UC-08 모델 갱신 | 타이머 | FR-20~25 | 타이머 → C-07 `retrain()` → C-08 이력 조회 → 학습·평가 → 채택 시 모델 교체, 결과 C-08 기록 |

#### 2.4.8 배치와 실행 단위

| 실행 단위 | 포함 구성 요소 | 실행 방식 |
| --- | --- | --- |
| 데스크톱 앱 프로세스 `pcrm.exe` | C-01, C-02, C-05\~C-09, C-04의 pipe 서버 | UI 스레드(Qt), 수집 스레드(2초), 제어 스레드(10초·이벤트), 저장 스레드(단일 기록), 학습 작업(낮은 우선순위) |
| Native Messaging 호스트 `pcrm_host.exe` | C-04 | Edge가 확장 연결 시 실행, 표준 입출력 ↔ named pipe 중계 |
| Edge 확장 | C-03 | Manifest V3 서비스 워커 |
| 로컬 파일 | C-08 | `%LOCALAPPDATA%\pcrm\pcrm.db` |

#### 2.4.9 구조적 설계: 배경도 → 자료흐름도 → 구조도

구조적 설계 방법에 따라 시스템 전체를 하향식으로 정리하였다. 정점인 시스템 배경도는 과제 1의 시스템 문맥도(그림 1-1)이며, 시스템 내부의 자료 흐름은 제어 루프의 자료흐름도(그림 3-2)로 나타냈다. 이를 모듈 호출 관계로 옮긴 구조도는 다음과 같다.

![그림 3-6. 구조도 (Structure chart)](report/figures/chart.png)

### 2.5 \[4단계\] 검증 및 승인

#### 2.5.1 응집도·결합도 평가

모든 구성 요소는 기능적 또는 순차적 응집을, 구성 요소 간 관계는 데이터 결합을 목표로 한다. 설계 중 발견한 낮은 품질의 후보는 아래와 같이 분리하였다.

| 구성 요소 | 응집도 | 근거 | 주요 결합 | 근거 |
| --- | --- | --- | --- | --- |
| C-01 자원 수집기 | 기능적 | ‘현재 자원 상태 측정’ 한 가지 목적 | 데이터 | `Snapshot`만 반환 |
| C-02 대상 레지스트리 | 교환적 | 같은 입력(프로세스·탭)을 사용해 대상 목록 생성 | 데이터 | `Target` 목록만 제공 |
| C-04 연결 브리지 | 기능적 | 메시지 중계 | 데이터 | 명령·결과 객체 |
| C-05 정책 엔진 | 순차적 | 상태 판단의 출력이 후보 선정의 입력 | 데이터 | 실행기에 `Decision`만 전달, 내부를 조작하지 않음 |
| C-06 조치 실행기 | 기능적 | 조치 실행·복구만 담당 | 데이터 | `ActionResult`로 성공·거부·없음을 보고만 하고 호출자의 흐름을 지시하지 않음 |
| C-07 재사용 예측기 | 순차적 | 특징 추출 → 학습 → 추론 | 데이터 | 확률 사전만 반환 |
| C-08 이력 저장소 | 기능적 (테이블별 Repository) | 테이블마다 별도 클래스 | 스탬프 (허용) | 레코드 단위 저장이 본질. 필요한 열만 가진 레코드 타입을 별도 정의 |

| 피한 설계 | 문제 (강의 기준) | 채택한 설계 |
| --- | --- | --- |
| ‘유틸’ 모듈에 Windows 호출·로그·설정을 모음 | 논리적·우연적 응집 | 수집용 호출은 C-01, 제어용 호출은 C-06으로 분리 |
| 시작 시 한꺼번에 실행되는 초기화를 한 모듈로 묶음 | 시간적 응집 | 각 구성 요소가 자기 초기화를 가지고, 시작 순서만 앱이 조립 |
| 현재 상태를 전역 변수로 모든 모듈이 공유 | 공통 결합 | 상태는 C-05가 소유하고 다른 구성 요소에는 값으로 전달 |
| `execute(target, mode="force")`처럼 플래그로 실행기 내부 흐름을 바꿈 | 제어 결합, 보호 검사 우회 위험 | 실행기에 강제 옵션을 두지 않고 보호 재검사를 항상 수행 |

#### 2.5.2 좋은 설계 조건 점검

| 조건 (1.4) | 충족 방법 | 판정 |
| --- | --- | --- |
| 1. 요구 분석 내용을 모두 포함 | FR 30개·NFR 7개를 모두 구성 요소에 할당 (2.5.4) | 충족 |
| 2. 추적 가능 | F → FR/NFR → C → U → WBS 식별자 연결 | 충족 |
| 3. 변화에 적응 | 예측기·브리지·실행기를 인터페이스 뒤에 두어 모델·브라우저·OS API 교체 가능 | 충족 |
| 4. 변경 영향의 국지화 | 계층 모델과 데이터 결합. 예: 임계값 변경은 C-05의 `PolicyConfig`만 수정 | 충족 |
| 5. 읽기 쉬운 설계서 | 구성 요소마다 단일 책임을 한 문장으로 정의하고 그림·표로 표현 | 검토 필요 (승인 시 확인) |

#### 2.5.3 산출물 간 일관성 점검

| 점검 관계 | 강의 기준 | 본 설계의 확인 내용 |
| --- | --- | --- |
| 기능 모델 ↔ 구조 모델 | 클래스 이름이 유스케이스 설명에 나타나야 함 | 클래스 다이어그램(그림 3-4)의 클래스·데이터 객체(Target, Snapshot, Decision, ActionResult 등)가 UC-01\~UC-08의 설명에 모두 등장 |
| 기능 모델 ↔ 행위 모델 | 유스케이스마다 시퀀스 1개, 액터 일치 | UC-01~UC-08 모두 시퀀스 대응(2.4.7 표, 그림 3-5), 액터는 유스케이스 다이어그램(그림 3-3)과 일치 |
| 구조 모델 ↔ 행위 모델 | 상태 머신의 메시지는 클래스 오퍼레이션이어야 함 | U-03 상태 전이의 입력 `update_state()`가 `StateMachine` 클래스의 오퍼레이션으로 정의됨 |

#### 2.5.4 요구사항 추적표

| 요구사항 | 구성 요소 | 유닛 | 과제 1 WBS |
| --- | --- | --- | --- |
| FR-01\~FR-03, FR-06 | C-01, C-02 | U-01 | 2.1, 3.1 |
| FR-04, FR-05 | C-03, C-04, C-02, C-09 | U-02, U-01 | 2.2, 3.2 |
| FR-07, FR-08, FR-10 | C-09, C-08, C-05 | U-03 (묶음 전환) | 3.4, 3.5 |
| FR-09, FR-11\~FR-15 | C-02, C-05 | U-01, U-03 | 3.4 |
| FR-16, FR-17, FR-19 | C-06, C-08 | U-04 | 2.1, 3.4 |
| FR-18 | C-04, C-06 | U-02, U-04 | 3.2, 3.4 |
| FR-20\~FR-22 | C-07, C-05 | U-05, U-03 | 4.1, 4.2 |
| FR-23\~FR-25 | C-07, C-08 | U-05 | 3.3, 4.3 |
| FR-26\~FR-28 | C-09, C-08 | — | 3.5 |
| FR-29, FR-30, NFR-07 | C-05(실행 모드), C-09, C-08 | U-03 | 3.5, 5.2 |
| NFR-01, NFR-02 | 실행 단위 스레드 분리 | U-01, U-05 | 5.1 |
| NFR-03, NFR-06 | C-05, C-06 (이중 보호 검사) | U-03, U-04 | 5.1 |
| NFR-04 | C-03, C-08 | U-02 | 3.2, 3.3 |
| NFR-05 | 전체 | 전체 | 5.1 |

FR-26\~FR-28의 화면과 저장소는 상위 설계(2.4.5, 2.4.6)로 갈음하고 상세 설계 대상 5개에서는 제외하였다.

## 3. 상세 설계 (유닛 설계)

구현 핵심이 되는 유닛 5개를 강의의 하위 설계 항목(모듈 설계·자료구조 설계·알고리즘 설계)에 따라 작성한다. 유닛은 제어 루프의 필터 순서(수집 → 연동 → 판단 → 실행 → 예측)로 선정하였으며, 화면(C-09)과 저장소(C-08)는 상위 설계로 갈음한다.

| 유닛 | 이름 | 구성 요소 | 주요 요구사항 | WBS | 예상 LOC (과제 1) |
| --- | --- | --- | --- | --- | --: |
| U-01 | 자원 수집·대상 식별 유닛 | C-01, C-02 | FR-01\~FR-03, FR-06, FR-09 | 3.1 | 236.7 |
| U-02 | Edge 연동 유닛 | C-03, C-04 | FR-04, FR-05, FR-18, NFR-04 | 3.2 | 416.7 |
| U-03 | 정책 엔진 유닛 | C-05 | FR-10\~FR-15, FR-22, FR-29, NFR-03 | 3.4 | 약 250 |
| U-04 | 조치 실행 유닛 | C-06 | FR-16\~FR-19, NFR-03, NFR-06 | 3.4 | 약 225 |
| U-05 | 재사용 예측 유닛 | C-07 | FR-20\~FR-25 | 4.1\~4.3 | 358.3 |

U-03과 U-04는 과제 1의 ‘묶음·보호·RAM/CPU 제어·복구’ 모듈(475.0 LOC)을 두 유닛으로 나눈 것이다. 설계 중 새로 정한 수치는 ‘설계 가정값’으로 표시하며 기술 검증(WBS 2.1·2.2) 후 조정한다.

### 3.1 U-01 자원 수집·대상 식별 유닛

**모듈 설계.** 2초마다 PC 자원과 전면 창을 측정하고, 프로세스와 탭을 관리 단위인 `Target`으로 통합한다. 하나의 앱은 여러 프로세스를 가질 수 있으므로(과제 1 제약) 앱 `Target`은 같은 실행 파일의 프로세스 묶음으로 정의한다. 파일은 `pcrm/observe/collector.py`, `pcrm/observe/registry.py`이다.

```python
# 인터페이스
class ResourceCollector:
    def __init__(self, own_pid: int) -> None: ...
    def collect(self) -> Snapshot: ...            # FR-01, FR-02, FR-03

class TargetRegistry:
    def update(self, snap: Snapshot, tabs: list[TabInfo] | None, now: float) -> list[TargetEvent]: ...
    def targets(self) -> list[Target]: ...       # 복사본 반환 (공통 결합 방지)
    def set_protection(self, key: str, p: Protection) -> None: ...   # FR-08
    def resolve(self, key: str) -> Target | None: ...                # 실행 직전 동일성 확인 (FR-06)
```

**자료구조 설계.**

```python
@dataclass(frozen=True)
class ProcInfo:
    pid: int; create_time: float; name: str; exe: str | None
    cpu_pct: float          # 전체 논리 CPU 대비 % (NFR-01과 같은 기준)
    ws_bytes: int           # 작업 집합
    private_bytes: int; session_id: int

@dataclass(frozen=True)
class Snapshot:
    ts: float; cpu_pct: float; mem_pct: float; avail_mb: int
    procs: dict[tuple[int, float], ProcInfo]   # 키 = (PID, 시작 시각)
    fg_pid: int | None

class Kind(Enum): APP = 1; TAB = 2
class Protection(Enum): PROTECTED = 1; ALLOWED = 2
class Control(Enum): OK = 1; SYSTEM = 2; BROWSER = 3; SELF = 4; NO_ACCESS = 5

@dataclass
class Target:
    key: str                # 앱: "app:<exe 이름>", 탭: "tab:<host>#<tab_id>"
    kind: Kind; name: str
    pids: list[tuple[int, float]]              # 앱만 사용
    tab_id: int | None                          # 탭만 사용
    protection: Protection; control: Control
    active: bool; audible: bool
    last_active: float; idle_s: float
    ws_bytes: int; cpu_pct: float
```

| 변수·상수 | 값 | 의미 |
| --- | --- | --- |
| `COLLECT_INTERVAL_S` | 2.0 | 수집 주기 (FR-01) |
| `BROWSER_EXE` | msedge.exe, chrome.exe, firefox.exe | 프로세스 단위 제어 금지 (NFR-06) |
| `SYSTEM_RULE` | session 0, PID ≤ 4, Windows 디렉터리 서비스 | 시스템 대상 제외 |
| `_proc_cache` | dict\[(pid, ctime), psutil.Process\] | CPU 사용률 계산용 객체 재사용 |
| `_targets` | dict\[str, Target\] | 레지스트리 내부 상태 (외부에는 복사본만 제공) |

**알고리즘 설계.**

```text
procedure collect():
    vm  ← psutil.virtual_memory();  cpu ← psutil.cpu_percent(None)
    procs ← {}
    for p in psutil.process_iter([pid, name, exe, create_time]):
        key ← (p.pid, p.create_time)
        try:
            proc ← _proc_cache.get(key) or cache(p)          # 새 프로세스는 다음 주기부터 CPU 값 유효
            mi ← proc.memory_info()
            procs[key] ← ProcInfo(..., cpu_pct = proc.cpu_percent(None) / cpu_count, ws_bytes = mi.wset)
        except NoSuchProcess: continue                         # 측정 중 종료
        except AccessDenied: procs[key] ← ProcInfo(값 없음, 접근 불가 표시)
    remove cache entries whose key ∉ procs
    hwnd ← GetForegroundWindow();  fg ← GetWindowThreadProcessId(hwnd) if hwnd ≠ 0 else None
    return Snapshot(now, cpu, vm.percent, vm.available/2^20, procs, fg)

procedure update(snap, tabs, now):
    groups ← group snap.procs by exe name (자기 자신·빈 이름 제외)
    for (exe, plist) in groups:
        t ← _targets.get("app:"+exe) or new Target(protection = PROTECTED)   # FR-09 신규는 보호
        t.pids ← plist;  t.ws_bytes ← Σ ws;  t.cpu_pct ← Σ cpu
        t.control ← classify(exe, plist)                     # SYSTEM / BROWSER / NO_ACCESS / OK
        t.active ← (snap.fg_pid ∈ plist)
    if tabs ≠ None:                                           # 확장 연결 중일 때만 갱신
        for tab in tabs: 탭 Target 갱신 (신규는 PROTECTED, audible 탭은 활성과 같이 취급)
        브라우저가 전면이면 활성 탭만 active = true
    for t in _targets: if t.active: t.last_active ← now;  t.idle_s ← now − t.last_active
    활성 전환·생성·삭제를 TargetEvent로 반환 → C-08 usage_events 기록

procedure resolve(key):
    t ← _targets.get(key);  if t = None: return None
    for (pid, ctime) in t.pids:                               # PID 재사용 방지 (FR-06)
        if psutil.Process(pid).create_time() ≠ ctime: remove (pid, ctime)
    return t if t.pids or t.kind = TAB else None
```

**예외 처리.** 측정 중 종료된 프로세스는 건너뛰고, 접근 거부 프로세스는 목록에는 표시하되 `NO_ACCESS`로 분류해 조치 대상에서 빠진다. 잠금 화면처럼 전면 창이 없으면 `fg_pid = None`으로 두고 모든 앱을 비활성으로 본다. 확장이 연결되지 않으면 `tabs = None`이 되어 탭 정보는 갱신하지 않는다.

### 3.2 U-02 Edge 연동 유닛

**모듈 설계.** 클라이언트-서버 모델에서 클라이언트인 Edge 확장(C-03)과, 확장을 데스크톱 앱에 이어 주는 연결 브리지(C-04)로 구성한다. 브리지는 Edge가 실행하는 Native Messaging 호스트와 앱 안의 `BridgeClient`로 나뉜다. 메시지 형식은 이 유닛 안에만 두고(정보 은닉), 다른 구성 요소에는 `TabInfo`와 명령 결과만 노출한다. 파일은 `extension/manifest.json`, `extension/background.js`, `pcrm/bridge/host.py`, `pcrm/bridge/client.py`이다.

```python
# 인터페이스 (앱 쪽)
class BridgeClient:
    def start(self) -> None: ...                      # named pipe 서버 스레드 시작
    def is_connected(self) -> bool: ...
    def tabs(self) -> list[TabInfo] | None: ...       # 연결 끊김이면 None
    def send(self, cmd: DiscardCommand, timeout_s: float = 3.0) -> CommandResult: ...
    def on_tab_event(self, cb: Callable[[TabEvent], None]) -> None: ...
```

**자료구조 설계: 메시지 규약.** 모든 메시지는 `type` 필드를 가진 JSON이며, Native Messaging 규칙에 따라 4바이트 길이 접두어를 붙인다.

| type | 방향 | 필드 | 용도 |
| --- | --- | --- | --- |
| `hello` | 확장 → 앱 | version, browser | 연결 시작·버전 확인 |
| `tabs_snapshot` | 확장 → 앱 | tabs\[\]: tab\_id, window\_id, host, active, audible, pinned, discarded, last\_accessed | 전체 탭 목록 (FR-04) |
| `tab_event` | 확장 → 앱 | kind(activated/created/removed/updated), tab\_id, ts, status | 활성화·복귀 측정 |
| `discard` | 앱 → 확장 | req\_id, tab\_id | 탭 내용 내리기 요청 |
| `result` | 확장 → 앱 | req\_id, ok, error(ACTIVE/AUDIBLE/NO\_TAB/FAILED) | 명령 결과 |
| `ping` / `pong` | 양방향 | ts | 연결 유지 확인 |

탭은 URL 전체·제목·본문을 보내지 않고 `host`만 보낸다(NFR-04). `BridgeClient`는 `state ∈ {DISCONNECTED, CONNECTED}`, `pending: dict[req_id, Future]`, `last_pong: float`, 마지막 `tabs_snapshot`을 내부에 보관한다.

**알고리즘 설계.**

```text
[확장 background.js]
on start:
    port ← chrome.runtime.connectNative("com.pcrm.host")
    port.post(hello);  port.post(tabs_snapshot(await chrome.tabs.query({})))
on tabs.onActivated / onCreated / onRemoved / onUpdated(status, audible, discarded):
    port.post(tab_event(...))
on port message m:
    if m.type = "discard":
        tab ← chrome.tabs.get(m.tab_id)            # 없으면 result(NO_TAB)
        if tab.active:  post result(ACTIVE)      # 현재 보는 탭은 거부
        elif tab.audible: post result(AUDIBLE)   # 영상·음악 재생 중은 거부
        else: chrome.tabs.discard(tab.id) → post result(ok)
    if m.type = "ping": post pong
on port disconnect:
    재연결 재시도 (1, 2, 4 … 최대 30초 간격)

[호스트 host.py]  stdin(4바이트 길이 + JSON) ↔ named pipe \\.\pipe\pcrm 양방향 중계

[앱 BridgeClient]
loop (pipe 수신 스레드):
    m ← read()
    case hello:          state ← CONNECTED
    case tabs_snapshot:  _tabs ← m.tabs
    case tab_event:      _tabs 갱신;  등록된 콜백 호출 (C-02, 복귀 측정)
    case result:         pending.pop(m.req_id).set_result(m)
    case pong:           last_pong ← now
every 10 s: send ping;  if now − last_pong > 25 s: on_disconnect()
on_disconnect():
    state ← DISCONNECTED;  _tabs ← None                 # 신규 탭 제어 중단 (FR-18)
    모든 pending → CommandResult(error = DISCONNECTED);  오류 기록
send(cmd):
    if state ≠ CONNECTED: return CommandResult(error = DISCONNECTED)
    pending[cmd.req_id] ← Future;  write(cmd);  return wait(timeout_s) or CommandResult(error = TIMEOUT)
```

**예외 처리.** 연결이 끊기면 `tabs()`가 `None`을 반환하므로 정책 엔진은 탭을 후보에서 제외하고, 앱 제어는 계속한다. 확장은 활성·재생 중 탭을 다시 한번 거부해 앱의 판단과 실제 탭 상태의 시간 차이를 막는다. Manifest V3 서비스 워커가 Native 연결 중에도 유지되는지는 WBS 2.2에서 먼저 검증한다.

### 3.3 U-03 정책 엔진 유닛

**모듈 설계.** 제어 루프의 판단 필터로, ‘무엇을 할지’만 결정하고 실제 실행은 U-04에 맡긴다. 메모리·CPU 상태 머신, 보호 검사, 후보 선정, 빈도 제한, 시험 모드(A·B·C)를 담당한다. 모든 임계값은 `PolicyConfig` 한 곳에 모아 값 변경의 영향을 이 클래스로 국한한다. 파일은 `pcrm/control/policy.py`, `pcrm/control/state.py`이다.

```python
# 인터페이스
class StateMachine:
    def update_state(self, snap: Snapshot) -> StateChange | None: ...   # FR-13, FR-14

class PolicyEngine:
    def __init__(self, cfg: PolicyConfig, mode: RunMode) -> None: ...
    def evaluate(self, ctx: EvalContext) -> list[Decision]: ...         # FR-11, FR-12, FR-15~FR-17, FR-22
    def on_bundle_switch(self, bundle_id: str) -> None: ...             # FR-10: 즉시 재평가 요청
    def on_stop(self) -> list[Decision]: ...                            # 모든 RESTORE_PRIO 결정 반환
```

**자료구조 설계.**

```python
class MemState(Enum): NORMAL = 0; ELEVATED = 1; CRITICAL = 2
class CpuState(Enum): NORMAL = 0; HIGH = 1
class RunMode(Enum): A_OBSERVE = 1; B_FIXED = 2; C_PERSONAL = 3      # FR-29
class ActionKind(Enum): DISCARD_TAB = 1; TRIM_WS = 2; LOWER_PRIO = 3; RESTORE_PRIO = 4

@dataclass(frozen=True)
class TabRule: min_idle_s: int; max_p: float; min_gap_s: int

@dataclass(frozen=True)
class PolicyConfig:                       # 과제 1·2의 초기 정책값
    tab: dict[MemState, TabRule] = {NORMAL: TabRule(1800, 0.1, 300),
                                    ELEVATED: TabRule(900, 0.2, 60),
                                    CRITICAL: TabRule(300, 0.4, 20)}
    mem_up: dict = {ELEVATED: 75, CRITICAL: 85}; mem_down: dict = {CRITICAL: 80, ELEVATED: 70}
    app_idle_s: int = 1800; app_max_p: float = 0.1; app_gap_s: int = 600
    cpu_high: int = 90; cpu_low: int = 70; consecutive: int = 2
    bg_cpu_min_pct: float = 5.0           # 설계 가정값: ‘CPU 작업 실행 중’ 판정 기준
    regrow_skip_ratio: float = 0.8        # 설계 가정값: 60초 내 80% 이상 재증가한 앱은 보류

@dataclass(frozen=True)
class EvalContext:
    snap: Snapshot; targets: list[Target]; p: dict[str, float] | None   # None = 고정 규칙 (FR-25)
    grace: dict[str, float]               # 개인화 유예 배수 (U-05)
    history: ActionHistoryView            # 최근 조치 시각·재증가율 조회용 (읽기 전용)
    tabs_available: bool

@dataclass(frozen=True)
class Decision:
    kind: ActionKind; target_key: str; reason: str
    mem_state: MemState; p: float | None
```

내부 변수는 `mem_state`, `cpu_state`, 상태별 연속 관찰 횟수 `_up_count`·`_down_count`, 마지막 탭 정리 시각 `_last_tab_action`, 앱별 마지막 작업 집합 조절 시각 `_last_trim[key]`, 우선순위를 낮춘 대상 집합 `_lowered`이다.

**알고리즘 설계: 메모리 상태 머신.** 오르는 기준과 내리는 기준을 다르게 두어 임계값 근처에서 상태가 반복 전환되는 것을 막는다.

| 현재 상태 | 조건 (연속 2회 관찰) | 다음 상태 | 탭 규칙 (비활성 / p / 간격) | 앱 작업 집합 |
| --- | --- | --- | --- | --- |
| NORMAL | mem ≥ 75% | ELEVATED | 30분 / < 0.1 / 5분당 1개 | 후보 평가만, 실행 보류 |
| NORMAL·ELEVATED | mem ≥ 85% | CRITICAL | (CRITICAL 규칙 적용) | — |
| ELEVATED | mem < 70% | NORMAL | 15분 / < 0.2 / 60초당 1개 | 허용 |
| CRITICAL | mem < 80% | ELEVATED | 5분 / < 0.4 / 20초당 1개 | 허용 |

CPU 상태는 별도로 NORMAL→HIGH(cpu ≥ 90%, 2회), HIGH→NORMAL(cpu < 70%, 2회)으로 전이한다. 상태가 한 번에 한 단계씩만 내려가므로 CRITICAL에서 바로 NORMAL로 가지 않는다(FR-14).

```text
procedure update_state(snap):
    up   ← next higher state whose mem_up threshold ≤ snap.mem_pct (없으면 현재 상태)
    down ← (snap.mem_pct < mem_down[mem_state]) and mem_state ≠ NORMAL
    _up_count   ← _up_count + 1 if up > mem_state else 0
    _down_count ← _down_count + 1 if down else 0
    if _up_count ≥ 2:   mem_state ← up;              reset counts; return change
    if _down_count ≥ 2: mem_state ← mem_state − 1;   reset counts; return change
    (CPU 상태도 같은 방식)
```

**알고리즘 설계: 평가와 후보 선정.**

```text
procedure evaluate(ctx):                     # 10초마다, 묶음 전환 시 즉시
    update_state(ctx.snap)
    eligible ← [t ∈ ctx.targets | t.protection = ALLOWED and t.control = OK
                                 and not t.active and not t.audible]          # FR-11, NFR-03
    decisions ← []
    use_p ← (mode = C_PERSONAL and ctx.p ≠ None)                            # p 없으면 B와 동일 (FR-25)

    # (1) 탭 내용 내리기 — 확장 연결 시에만 (FR-18)
    rule ← cfg.tab[mem_state]
    if ctx.tabs_available and now − _last_tab_action ≥ rule.min_gap_s:
        cand ← [t ∈ eligible | t.kind = TAB
                and t.idle_s ≥ rule.min_idle_s × grace(t)                     # 개인화 유예 (FR-24)
                and (not use_p or p(t) < rule.max_p)]
        order cand by (p asc, idle_s desc) if use_p else (idle_s desc)         # FR-22
        if cand: decisions += Decision(DISCARD_TAB, cand[0], reason)

    # (2) 앱 작업 집합 줄이기 — 부담 증가 이상에서만 실행 (FR-16)
    if mem_state ≥ ELEVATED:
        cand ← [t ∈ eligible | t.kind = APP and t.idle_s ≥ cfg.app_idle_s × grace(t)
                and (not use_p or p(t) < cfg.app_max_p)
                and now − _last_trim[t] ≥ cfg.app_gap_s
                and history.regrow_ratio(t) < cfg.regrow_skip_ratio]           # 재증가 큰 대상 보류
        order cand by ws_bytes desc;  if cand: decisions += Decision(TRIM_WS, cand[0])

    # (3) CPU 우선순위 (FR-17)
    if cpu_state = HIGH:
        for t ∈ eligible with kind = APP and t.cpu_pct ≥ cfg.bg_cpu_min_pct and t ∉ _lowered:
            decisions += Decision(LOWER_PRIO, t)
    restore ← [t ∈ _lowered | cpu_state = NORMAL or t.protection = PROTECTED or t.active]
    decisions += Decision(RESTORE_PRIO, t) for t in restore                    # 복구는 보호 여부와 무관하게 허용

    if mode = A_OBSERVE: log decisions as “미실행”; return []                   # 비교용 기준선
    return decisions                                                          # 후보 없으면 빈 목록
```

**예외 처리.** 예측기가 오류를 내거나 학습 데이터가 부족하면 `ctx.p = None`으로 고정 규칙을 쓰고, 이 구간의 결정에는 `reason`에 FALLBACK을 남겨 AI 동작과 구분한다(FR-25). 보호 설정이 바뀌면 다음 평가를 기다리지 않고 해당 대상의 RESTORE\_PRIO를 바로 만든다. 실행 모드는 시험 시작 시에만 바꾸며, 엔진 내부 흐름을 바꾸는 다른 플래그는 받지 않는다.

### 3.4 U-04 조치 실행 유닛

**모듈 설계.** 시스템에서 자원 제어 명령을 내보내는 유일한 구성 요소이다. 실행 직전에 보호·활성·동일성을 다시 검사해, 정책 엔진의 판단 이후 상황이 바뀌어도 보호 대상에 제한 명령이 나가지 않게 한다(NFR-03 이중 검사). Windows API 호출은 이 유닛 안에만 둔다. 파일은 `pcrm/control/executor.py`, `pcrm/platform/win_memory.py`, `pcrm/platform/win_priority.py`이다.

```python
# 인터페이스
class ActionExecutor:
    def __init__(self, registry: TargetRegistry, bridge: BridgeClient, store: ActionRepository) -> None: ...
    def execute(self, d: Decision) -> ActionResult: ...     # FR-16, FR-17, FR-15
    def restore_all(self) -> list[ActionResult]: ...        # 관리 중지·앱 종료 시 (FR-17)
    def on_target_activated(self, key: str, ts: float) -> None: ...   # 복귀 측정 시작 (FR-19)
```

**자료구조 설계.**

```python
class Status(Enum):
    OK = 1; SKIPPED_PROTECTED = 2; SKIPPED_ACTIVE = 3; GONE = 4
    DENIED = 5; DISCONNECTED = 6; REFUSED = 7; ERROR = 8

@dataclass(frozen=True)
class ActionResult:
    action_id: int; decision: Decision; status: Status
    before_ws: int | None; after_ws: int | None        # TRIM_WS
    before_prio: int | None; after_prio: int | None    # LOWER/RESTORE_PRIO
    error: str | None; ts: float

@dataclass
class PriorityEntry:                       # 복구용 원래 우선순위 장부 (DB에도 저장)
    pid: int; create_time: float; original: int; lowered_to: int

_ledger: dict[tuple[int, float], PriorityEntry]
_pending_returns: dict[str, int]           # target_key → 가장 최근 조치 action_id
```

| 상수 | 값 | 의미 |
| --- | --- | --- |
| `ACCESS` | PROCESS\_QUERY\_LIMITED\_INFORMATION \| PROCESS\_SET\_QUOTA | `EmptyWorkingSet`에 필요한 최소 권한 |
| `LOWER_TO` | BELOW\_NORMAL\_PRIORITY\_CLASS | 낮추는 단계는 한 단계로 제한 (IDLE까지 내리지 않음) |
| `EFFECT_OFFSETS_S` | 10, 60, 300 | 작업 집합 재증가 측정 시점 |
| `RETURN_WINDOW_S` | 1800 | 조치 후 이 시간 안의 활성화를 복귀로 기록 (설계 가정값) |
| `EARLY_RETURN_S` | 30 | 30초 내 복귀 = 불필요한 정리 지표 (과제 1 평가 지표) |

**알고리즘 설계.**

```text
procedure execute(d):
    t ← registry.resolve(d.target_key)                         # PID+시작 시각 재확인 (FR-06)
    if t = None:                         return record(d, GONE)
    if d.kind ≠ RESTORE_PRIO:                                   # 복구는 보호 대상에도 허용
        if t.protection = PROTECTED:     return record(d, SKIPPED_PROTECTED)    # NFR-03 이중 검사
        if t.active or t.audible:        return record(d, SKIPPED_ACTIVE)
        if t.control ≠ OK:               return record(d, DENIED)               # NFR-06
    case d.kind:
      TRIM_WS:
        before ← Σ ws(pid) for pid in t.pids
        for (pid, ctime) in t.pids:
            h ← OpenProcess(ACCESS, false, pid)
            if h = NULL: return record(d, DENIED, GetLastError())          # FR-18 생략
            ok ← EmptyWorkingSet(h);  CloseHandle(h)
        after ← Σ ws(pid);  r ← record(d, OK, before, after)
        schedule measure_effect(r.action_id, t, offsets = 10, 60, 300 s)       # 재증가 (FR-19)
      LOWER_PRIO:
        for (pid, ctime) in t.pids:
            p ← psutil.Process(pid);  orig ← p.nice()
            if orig ≤ LOWER_TO: continue                       # 이미 낮으면 건드리지 않음
            _ledger[(pid, ctime)] ← PriorityEntry(pid, ctime, orig, LOWER_TO);  persist
            p.nice(LOWER_TO)
      RESTORE_PRIO:
        for e in _ledger entries of t:
            if process (e.pid, e.create_time) alive and p.nice() = e.lowered_to:   # 사용자가 바꾼 값은 존중
                p.nice(e.original)
            remove e;  persist
      DISCARD_TAB:
        res ← bridge.send(DiscardCommand(new_req_id(), t.tab_id))
        status ← OK if res.ok else (DISCONNECTED | REFUSED | ERROR by res.error)
    _pending_returns[t.key] ← action_id  (제한 조치인 경우)
    return record(...)

procedure on_target_activated(key, ts):                       # U-01·U-02 이벤트에서 호출
    a ← _pending_returns.pop(key);  if a = None or ts − a.ts > RETURN_WINDOW_S: return
    if a.kind = DISCARD_TAB: latency ← (해당 탭 onUpdated status = complete 시각) − ts
    if a.kind = TRIM_WS:     latency ← (작업 집합 증가가 0.5초 간격 2회 연속 5% 미만이 된 시각) − ts   # 근사치
    store.record_return(a, ts, latency, within_30s = (ts − a.ts ≤ EARLY_RETURN_S))

procedure restore_all():                                     # 중지·종료·다음 시작 시(비정상 종료 대비)
    for e in _ledger (또는 DB에 남은 장부): execute(Decision(RESTORE_PRIO, e))
```

**예외 처리.** `OpenProcess` 실패나 `psutil.AccessDenied`는 DENIED로 기록하고 다음 대상으로 넘어간다. 대상이 그사이 종료되면 GONE이다. 우선순위 장부는 DB에도 저장해 앱이 비정상 종료되어도 다음 시작 때 원래 값으로 되돌린다. 작업 집합은 OS가 필요할 때 다시 채우므로 별도 복구 명령을 두지 않고, 효과가 일시적이었는지는 재증가 기록으로 판단한다.

### 3.5 U-05 재사용 예측 유닛

**모듈 설계.** 대상이 향후 5분 안에 다시 사용될 확률 p를 로지스틱 회귀로 예측하고, 복귀 기록으로 모델과 유예 배수를 갱신한다. 특징 추출 → 라벨 생성 → 학습 → 추론의 순차적 구조이며, 학습 알고리즘은 이 유닛 안에 숨겨 다른 모델로 바꿔도 U-03은 그대로 둔다. 파일은 `pcrm/predict/features.py`, `labeler.py`, `model.py`, `personalize.py`이다.

```python
# 인터페이스
class ReusePredictor:
    def predict(self, targets: list[Target], now: float) -> Prediction: ...   # FR-21
    def sample(self, targets: list[Target], now: float) -> None: ...          # 60초마다 학습 표본 생성
    def label_matured(self, now: float) -> int: ...                           # FR-23
    def retrain(self) -> ModelReport: ...                                      # FR-24 (작업 스레드)
    def grace(self, keys: list[str]) -> dict[str, float]: ...                 # 개인화 유예 배수

@dataclass(frozen=True)
class Prediction:
    p: dict[str, float] | None            # None = 고정 규칙 (FR-25)
    mode: str                             # "MODEL" | "FALLBACK"
    model_version: int | None
```

**자료구조 설계: 입력 특징 (FR-20).** 모든 특징은 예측 시각 t 이전에 관찰한 값만 사용한다.

| 특징 | 계산 | 출처 |
| --- | --- | --- |
| `log_idle` | log(1 + 마지막 사용 이후 초) | Target.idle\_s |
| `uses_1h`, `uses_24h` | 최근 1시간·24시간 활성화 횟수 | usage\_events |
| `active_min_24h` | 최근 24시간 활성 사용 시간(분) | usage\_events |
| `in_bundle` | 현재 작업 묶음 구성원이면 1 | bundle\_members |
| `hour_sin`, `hour_cos` | 시각의 주기 변환 | 예측 시각 |
| `mem_pct` | 현재 메모리 사용률 | Snapshot |
| `past_return_5m` | 이 대상이 과거 비활성이 된 뒤 5분 안에 돌아온 비율 (지난 14일) | usage\_events |
| `is_tab` | 탭이면 1, 앱이면 0 | Target.kind |

```python
@dataclass
class Sample:
    sample_id: int; ts: float; target_key: str
    x: list[float]                   # 위 표 순서의 특징 10개
    label: int | None                # t+300초 전에는 None

@dataclass(frozen=True)
class ModelReport:
    version: int; n_train: int; n_test: int; precision: float; recall: float; f1: float
    accepted: bool; mode: str

MIN_SAMPLES = 300; MIN_POSITIVES = 30           # 설계 가정값: 미달 시 FALLBACK
HORIZON_S = 300; SAMPLE_EVERY_S = 60
_pipeline = make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced", max_iter=200))
```

**알고리즘 설계.**

```text
procedure sample(targets, now):                             # 60초마다
    for t ∈ targets with protection = ALLOWED and not t.active:
        store Sample(now, t.key, features(t, now), label = None)

procedure label_matured(now):                               # 정답은 관찰 후에만 생성 (FR-23)
    for s ∈ samples with label = None and s.ts + HORIZON_S ≤ now:
        s.label ← 1 if ∃ ACTIVATE event of s.target_key in (s.ts, s.ts + HORIZON_S] else 0

procedure retrain():                                        # 하루 1회 유휴 시 또는 새 표본 500개마다
    D ← labeled samples ordered by ts
    if |D| < MIN_SAMPLES or Σ label < MIN_POSITIVES: return report(mode = FALLBACK)
    cut ← ts at 80% of D
    train ← {s | s.ts + HORIZON_S ≤ cut}                    # 예측 구간이 경계를 넘는 표본 제외
    test  ← {s | s.ts ≥ cut + HORIZON_S}                    # 5분 간격으로 미래 정보 누출 방지
    m ← clone(_pipeline).fit(train.x, train.y)
    rep ← precision / recall / F1 on test (임계 0.5)
    baseline ← 같은 test에서 고정 규칙(비활성 시간만)의 F1
    if rep.f1 ≥ max(current.f1, baseline): accept m, version += 1;  save to model_versions
    else: keep current model (없으면 FALLBACK)
    return rep

procedure predict(targets, now):
    if no accepted model: return Prediction(None, "FALLBACK", None)
    X ← [features(t, now) for t in targets]
    return Prediction({t.key: m.predict_proba(X)[i, 1]}, "MODEL", version)

procedure grace(keys):                                      # 개인화 유예 시간 (FR-24)
    for k in keys:
        n ← 최근 14일 제한 조치 수;  e ← 그중 30초 내 복귀 수
        r ← (e + 1) / (n + 10)                               # 표본이 적을 때 급변 방지
        g[k] ← clamp(1 + 2r, 1.0, 2.0)                       # 자주 돌아오는 대상은 최대 2배까지 더 기다림
    return g
```

**예외 처리.** 학습은 제어 루프와 분리된 낮은 우선순위 작업에서 실행하고 소요 시간·CPU를 별도로 기록한다(NFR-01). 학습이 실패하거나 시험 성능이 기준보다 낮으면 이전 모델을 유지한다. 고정 규칙으로 동작한 구간은 `mode = FALLBACK`으로 남겨, 데이터가 부족해 고정 규칙을 쓴 것을 AI 기능 완료로 보고하지 않는다(FR-25). 합성 데이터는 단위 시험에만, 실제 사용 기록은 개인화 평가에만 사용한다.

## 결론 및 과제 간 연계

과제 3은 과제 2의 요구사항 37개를 구성 요소 9개와 유닛 5개로 빠짐없이 할당하였다. 상위 설계는 강의의 아키텍처 구축 절차(요구사항 분석 → 아키텍처 분석 → 아키텍처 설계 → 검증 및 승인)를 따랐고, 계층·데이터 중심형·클라이언트-서버·MVC·데이터 흐름 모델을 각각의 위치에 적용하였다. 하위 설계는 유닛마다 강의의 하위 설계 항목인 모듈 설계(인터페이스)·자료구조 설계·알고리즘 설계와 예외 처리를 정의하였다. 유닛별 단위 시험 항목은 시험 단계 문서로 분리하였다. 설계 방법은 구조적 설계(배경도 → 자료흐름도 → 구조도)와 객체지향 설계(유스케이스·클래스·시퀀스)를 함께 적용하였다. 설계 내용을 문서로 남겨 구현·유지보수 단계에서 코드를 다시 해석하는 비용, 즉 기술 부채를 줄이는 것을 목표로 하였다.

| 과제 1의 원칙 | 과제 2의 요구사항 | 과제 3의 설계 반영 |
| --- | --- | --- |
| 명시적 보호 우선, 허용 대상만 제어 | FR-09, FR-11, NFR-03 | 신규 대상 기본 보호(U-01), 판단 시 제외(U-03), 실행 직전 재검사(U-04) |
| 앱 작업 집합과 탭 내용 내리기 구분 | FR-15, FR-16 | 상태별 별도 규칙(U-03), 서로 다른 실행 경로(U-04 → Windows / U-02 → Edge) |
| 재사용 예측·개인화는 필수 | FR-20\~FR-25 | 모델·고정 규칙 교체 인터페이스, FALLBACK 별도 기록(U-05) |
| 빈 RAM이 아닌 복귀 비용으로 평가 | FR-19, FR-29, FR-30, NFR-07 | 재증가·복귀 지연·30초 내 복귀 기록(U-04), A·B·C 실행 모드(U-03) |

다음 단계는 WBS 2.1·2.2에서 `EmptyWorkingSet`·우선순위 변경과 Native Messaging 연결을 먼저 검증하고, 설계 가정값(CPU 작업 판정 5%, 재증가 보류 80%, 최소 학습 표본 300개 등)을 검증 결과에 맞춰 조정하는 것이다.

## 참고자료

1. 과제 1: 프로젝트 관리, 과제 2: 요구사항 작성 (본인 작성, 2026).
2. CSE Software Engineering Lecture #5: Design, 영남대학교 소프트웨어공학 연구실 — 설계의 종류, 설계 개념, 아키텍처 구축 절차·모델, 응집도·결합도, 구조적·객체지향 설계.
3. 기술 참고: psutil API, Windows `GetForegroundWindow`·`EmptyWorkingSet`·`SetPriorityClass`, Edge/Chromium `tabs` API·Native Messaging, scikit-learn `LogisticRegression` (과제 1 참고자료와 동일).
