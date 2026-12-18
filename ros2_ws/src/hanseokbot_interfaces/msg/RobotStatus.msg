# 로봇 노드 상태 (1초마다). 웹 화면용 /hanseokbot/robot_status(String)·robot_detail(JSON)과 같은 내용을 형식을 갖춰 담는다.
builtin_interfaces/Time stamp
string hmi_state        # idle / writing / busy / error  (화면이 쓰는 4가지)
string fsm_state        # INIT IDLE CHECK PICK PREP WRITE PLACE DONE PAUSED ERROR RECOVER MAINT
string pen_at           # hand / holder / unknown
string job_text         # 쓰는 중인 글 (없으면 빈 문자열)
int32 stroke            # 끝낸 획 수
int32 strokes           # 전체 획 수 (모르면 0)
string error_code       # E1~E19 (오류 아니면 빈 문자열)
string error_message
bool paused
