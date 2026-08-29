# 01 — آلة حالات الشخصية

أهم نظام قابل للاستخراج في المشروع. 34 حالة تتحكم بكل شيء في الشخصية:
الحركة، التصويب، إطلاق النار، القفز، الانبطاح، دخول المركبات والقيادة.

## البنية الأساسية

ثلاثة أجزاء صغيرة ومستقلة تماماً في `Assets/UGameCoreUtilities/`:

### `IState` — عقد الحالة

```csharp
public interface IState
{
    object ParameterForEnteringState { get; set; }
    double LastTimeWhenActivated { get; set; }
    double LastTimeWhenDeactivated { get; set; }
    void OnBecameActive();
    void OnBecameInactive();
    void UpdateState();
    // ...
}
```

### `StateMachine` — محرّك التبديل (≈60 سطر)

يحتفظ بمؤشر واحد للحالة الحالية. النقطة المهمة في التصميم:

```csharp
// StateMachine.cs
bool m_isSwitchingState = false;

public void SwitchStateWithParameter(IState newState, object parameter)
{
    if (m_isSwitchingState)
        throw new Exception("Already switching state");   // يمنع التبديل المتداخل

    m_isSwitchingState = true;
    IState oldState = m_currentState;
    m_currentState = newState;                             // يُحدَّث قبل استدعاء أي callback

    if (oldState != null)
        F.RunExceptionSafe(() => {                         // استثناء في OnBecameInactive
            oldState.LastTimeWhenDeactivated = Time.timeAsDouble;
            oldState.OnBecameInactive();                   // لا يجب أن يُجمّد الآلة
        });

    m_isSwitchingState = false;
    // ثم تفعيل الحالة الجديدة
}
```

**درسان يستحقان النسخ:**

1. `m_currentState` يُحدَّث **قبل** استدعاء `OnBecameInactive`، فلو حاولت
   الحالة القديمة تبديل الحالة مجدداً داخل الـ callback فلن تدخل في حلقة لا نهائية.
2. الاستثناء داخل `OnBecameInactive` مُلتقَط عمداً — بتعليق صريح في الكود:
   لولا ذلك لبقيت `m_isSwitchingState = true` إلى الأبد وتجمّدت الآلة كلياً.
   هذا خطأ يقع فيه أغلب من يكتب آلة حالات لأول مرة.

### `StateContainer<T>` — سجل الحالات

قائمة بسيطة + بحث بالنوع (`GetState<T>()`). في `Ped` تُملأ من مكوّنات
`MonoBehaviour` الموجودة على الكائن نفسه — أي أن **كل حالة هي MonoBehaviour مستقل**.

## كيف تُدار الحالات في `Ped`

`Assets/Scripts/Behaviours/Ped/Ped.cs`

```csharp
private StateMachine m_stateMachine = new StateMachine();                      // :33
private readonly StateContainer<BaseScriptState> _stateContainer = new ...;    // :54

public BaseScriptState CurrentState => (BaseScriptState) m_stateMachine.CurrentState;
```

الحالة الابتدائية تُضبط على الخادم فقط:

```csharp
void Start()
{
    if (NetStatus.IsServer && null == this.CurrentState)
        this.SwitchState<StandState>();                                        // :195
}
```

### حلقة التحديث — أربع نقاط دخول

الشخصية لا تحتوي على منطق لعب بذاتها؛ هي **موجِّه** يمرّر كل إطار إلى الحالة النشطة:

```csharp
void Update()       { CurrentState?.UpdateState();      /* ... */  CurrentState?.PostUpdateState(); }
void LateUpdate()   { CurrentState?.LateUpdateState(); }
void FixedUpdate()  { CurrentState?.FixedUpdateState(); }
```

التقسيم مقصود ومهم:

| الدالة | متى | ماذا تفعل |
|---|---|---|
| `UpdateState()` | كل إطار | تقييد الموضع/الدوران، **وقرار تبديل الحالة** |
| `PostUpdateState()` | بعد كل شيء في `Update` | تنظيف، ضبط متأخر |
| `LateUpdateState()` | بعد تحديث كل الكائنات | **الكاميرا + الأنيميشن** |
| `FixedUpdateState()` | خطوة الفيزياء | الاتجاه، الدوران، الحركة |

وضع الكاميرا والأنيميشن في `LateUpdate` هو الصحيح: الكاميرا يجب أن تتبع
موضعاً **نهائياً** للشخصية، والأنيميشن يجب ألا يتأخر إطاراً كاملاً عن الحركة.

## شجرة الحالات

```
BaseScriptState  (MonoBehaviour, IPedState)  ── 357 سطر: الكاميرا، أحداث الأزرار، الأضرار
│
├── BaseMovementState                     ── حالات الحركة على القدمين
│   ├── StandState / WalkState / RunState / SprintState
│   ├── JumpState / RollState / PanicState / SurrenderState
│   ├── CrouchState → CrouchMoveState
│   └── BaseAimMovementState  (796 سطر — أضخم ملف)
│       ├── StandAimState / WalkAimState / RunAimState / CrouchAimState
│       └── BaseFireMovementState
│           └── StandFireState / RunFireState / CrouchFireState
│
├── BaseVehicleState                      ── حالات المركبة
│   ├── VehicleEnteringState / VehicleExitingState / VehicleSittingState
│   └── DriveByState → DriveByFireState
│
└── FlyState                              ── وضع المطوّر (noclip)
```

وثلاث واجهات وسمية (marker interfaces) للاستعلام السريع:
`IAimState` و `IFireState` و `ICrouchState` و `IVehicleState`.

مثال على فائدتها — موضع إطلاق النار يُسأل عنه بشكل متعدد الأشكال:

```csharp
// Ped.cs
public Vector3 FirePosition => this.CurrentState is IAimState aimState
    ? aimState.GetFirePosition()
    : this.transform.position;
```

## قرار الانتقال — مركزي وليس موزّعاً

هذه هي الفكرة المعمارية الأهم. بدل أن تعرف كل حالة "إلى أين أذهب"،
هناك **دالة ساكنة واحدة** تُخرج نوع الحالة المطلوبة من المُدخلات:

```csharp
// BaseMovementState.cs
public static System.Type GetMovementStateToSwitchToBasedOnInput(Ped ped)
{
    if (ped.IsJumpOn && ped.GetStateOrLogError<JumpState>().CanJump()) return typeof(JumpState);
    if (ped.IsWalkOn)   return typeof(WalkState);
    if (ped.IsRunOn)    return typeof(RunState);
    if (ped.IsSprintOn)
        return (ped.CurrentWeapon != null && !ped.CurrentWeapon.CanSprintWithIt)
            ? typeof(RunState)          // سلاح ثقيل → لا يمكن الركض السريع
            : typeof(SprintState);
    if (ped.IsPanicButtonOn) return typeof(PanicState);
    return typeof(StandState);
}
```

هذا يعني أن إضافة حالة حركة جديدة تتطلب تعديل **مكان واحد**، لا 12 مكاناً.

### منع الاهتزاز بين الحالات (state thrashing)

مشكلة كلاسيكية: اللاعب على الحد بين المشي والركض فتتبدّل الحالة عشرات المرات
في الثانية ويتقطّع الأنيميشن. الحل هنا زمني ومزدوج:

```csharp
public static bool EnoughTimePassedToSwitchBetweenMovementStates(
    BaseMovementState currentState, BaseMovementState targetState)
{
    // 1. الحالة الحالية يجب أن تكون نشطة لمدة كافية
    if (currentState.TimeSinceActivated < currentState.TimeUntilStateCanBeSwitchedToOtherMovementState)
        return false;

    // 2. الحالة الهدف يجب ألا تكون قد غادرت للتوّ
    if (targetState.TimeSinceDeactivated < targetState.TimeUntilStateCanBeEnteredFromOtherMovementState)
        return false;

    return true;
}
```

الشرط الثاني هو الذكي: يمنع الارتداد `A → B → A` السريع تحديداً، وليس فقط
التبديل المتكرر عموماً. وللتصويب هناك قيد ثالث — تُفحص **كل** حالات التصويب
المخزّنة مسبقاً (`ped.CachedAimStates`) قبل السماح بالعودة إلى وضع التصويب.

## الأنيميشن

كل حالة حركة تُصرّح بأنيميشنين — بسلاح وبدونه:

```csharp
public abstract class BaseMovementState : BaseScriptState
{
    public abstract AnimId movementAnim { get; }        // بدون سلاح
    public abstract AnimId movementWeaponAnim { get; }  // بسلاح

    protected override void UpdateAnims()
    {
        m_ped.PlayerModel.PlayAnim(
            m_ped.CurrentWeapon != null ? this.movementWeaponAnim : this.movementAnim);
    }
}
```

**تنبيه مهم عند النقل:** المشروع الأصلي يستخدم نظام الأنيميشن القديم
(`UnityEngine.Animation` مع `clip.legacy = true`) لأنه يبني الـ `AnimationClip`
برمجياً وقت التشغيل من ملفات `.ifp`:

```csharp
// Importing/Conversion/Animation.cs
var clip = new UnityEngine.AnimationClip();
clip.legacy = true;                      // ضروري للبناء وقت التشغيل
private const float TimeScale = 1f / 64f;   // إطارات GTA → ثوانٍ
```

نحن لسنا مضطرين لذلك. **استخدم `Animator` (Mecanim)** واجعل الحالات تضبط
معاملات (parameters) بدل استدعاء `PlayAnim` مباشرة:

```csharp
// النسخة المقترحة لنا
protected override void UpdateAnims()
{
    _animator.SetFloat("Speed", m_ped.Velocity.magnitude);
    _animator.SetBool("Armed", m_ped.CurrentWeapon != null);
}
```

تحصل بذلك على المزج (blending) والانتقالات مجاناً، وهي أكبر نقطة ضعف
في النسخة الأصلية (الانتقالات فيها حادّة).

## أحداث الإدخال — لا استقصاء داخل الحالات

الحالات لا تقرأ `Input` بنفسها. `PlayerController` يقرأ الإدخال ويستدعي
دوال على الحالة النشطة:

```csharp
// IPedState
void OnFireButtonPressed();
void OnAimButtonPressed();
void OnJumpPressed();
void OnCrouchButtonPressed();
void OnSubmitPressed();          // دخول/خروج مركبة
void OnNextWeaponButtonPressed();
```

هذا يجعل نفس الحالة تعمل بثلاثة مصادر إدخال دون تعديل: لاعب محلي،
ذكاء اصطناعي، أو أمر قادم من الشبكة. راجع [05](05-networking.md).

## ما نأخذه لـ Master-of-losers

**انسخ كما هو** (MIT، بلا اعتماديات):
`UGameCoreUtilities/IState.cs`، `StateMachine.cs`، `StateContainer.cs` — ثلاثة ملفات صغيرة.

**أعِد بناءه مبسّطاً:**
`BaseScriptState` بدون `m_isServer` إن كانت لعبتك أحادية، وبدون
`PedSync` — أي احذف كل فرع `if (m_isServer) ... else PedSync.Local...`.

**ابدأ بـ 6 حالات لا 34:**
`Stand`, `Walk`, `Run`, `Jump`, `Aim`, `Fire`. البنية تتوسّع خطياً؛
الحالات الـ34 هي نتيجة سنوات، لا نقطة بداية.

**احتفظ بهذه الأفكار الثلاث بالتحديد:**
1. قرار الانتقال في دالة ساكنة واحدة.
2. حماية زمنية ثنائية الاتجاه ضد الاهتزاز.
3. أربع نقاط دخول منفصلة للتحديث (Update / PostUpdate / LateUpdate / FixedUpdate).
