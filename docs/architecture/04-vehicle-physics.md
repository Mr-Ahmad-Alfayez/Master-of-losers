# 04 — فيزياء المركبات

`Assets/Scripts/Behaviours/Vehicles/` — 14 ملفاً، حوالي 3,000 سطر.
ملف الفيزياء نفسه صغير جداً: `Vehicle_Physics.cs` — 239 سطراً فقط.

## البنية: ملف واحد مقسّم إلى أجزاء (partial class)

```
Vehicle.cs             603 سطر   الأساس، الدورة الحياتية
Vehicle_Spawning.cs    780 سطر   بناء العجلات والمقاعد من النموذج
Vehicle_Physics.cs     239 سطر   القيادة
Vehicle_Damage.cs      325 سطر   الأضرار والانفجار
Vehicle_Radio.cs       250 سطر   الراديو
Vehicle_Networking.cs    0 سطر   (فارغ — المزامنة في مكان آخر)
```

هذا نمط جيد للنسخ: صنف `partial` واحد بملفات موضوعية بدل صنف واحد
بألفي سطر أو تركيبة معقّدة من المكوّنات.

## مصدر الحقيقة: `Handling` — بيانات لا كود

كل خصائص المركبة تأتي من بيانات، ليست ثوابت في الكود:

```csharp
public class Car {
    [Column(1)]  public float Mass;
    [Column(3)]  public float Drag;
    [Column(13)] public float TransmissionEngineAccel;
    [Column(17)] public float BrakeDecel;
    [Column(18)] public float BrakeBias;              // 0 = خلفي بالكامل، 1 = أمامي
    [Column(20)] public float SteeringLock;           // أقصى زاوية توجيه (درجات)
    [Column(21)] public float SuspensionForceLevel;
    [Column(22)] public float SuspensionDampingLevel;
    [Column(24)] public float SuspensionUpperLimit;
    [Column(25)] public float SuspensionLowerLimit;
    public Vector3  CentreOfMass;
    public DriveType TransmissionDriveType;           // Forward / Rear / Four
}
```

(الـ `[Column(n)]` لأن المصدر ملف `handling.cfg` نصّي في GTA. **بالنسبة لنا:**
اجعله `ScriptableObject` وستحصل على تحرير في المحرر ومعاينة فورية مجاناً.)

## طبقة المعايرة العامة

بين البيانات الخام والفيزياء توجد طبقة معاملات قياس عامة —
`VehiclePhysicsConstants`:

```csharp
[Watched] public float DragScale             = 1 / 100f;
[Watched] public float AccelerationScale     = 50f;
[Watched] public float BreakingScale         = 1.0f;
[Watched] public float SuspensionForceScale  = 10000f;
[Watched] public float SuspensionDampingScale = 1000f;
[Watched] public float MassScale             = 1f;

[Watched] public float ForwardFrictionExtremumSlip  = 0.5f;
[Watched] public float ForwardFrictionExtremumValue = 1.5f;
// ... إلخ
```

ثم تُطبَّق ضرباً:

```csharp
_rigidBody.drag = HandlingData.Drag * vals.DragScale;
_rigidBody.mass = HandlingData.Mass * vals.MassScale;
_rigidBody.centerOfMass = HandlingData.CentreOfMass;
```

**لماذا هذا مهم:** أرقام GTA بوحدات محرّكها الخاص، ولا معنى لها في Unity.
هذه الطبقة تحوّل نطاقاً إلى نطاق دون لمس بيانات المركبات الفردية.
تريد كل السيارات أثقل قليلاً؟ رقم واحد بدل 200 ملف.

### إعادة تحميل حيّة أثناء اللعب

الجزء الألطف — الصنف يراقب حقوله بالانعكاس (reflection) كل `FixedUpdate`:

```csharp
public static event Action<VehiclePhysicsConstants> Changed;

private void FixedUpdate() => CheckForChanges();

private void CheckForChanges()
{
    foreach (var field in _fields)
        if (!field.Key.GetValue(this).Equals(field.Value)) { HasChanged = true; break; }

    if (!HasChanged) return;
    // ... خزّن القيم الجديدة
    Changed?.Invoke(this);
}
```

وكل مركبة تشترك في الحدث:

```csharp
VConsts.Changed += UpdateValues;   // في InitializePhysics
```

النتيجة: تعدّل رقماً في الـ Inspector أثناء اللعب فتُحدَّث **كل** المركبات فوراً.
هذا يقلّص دورة معايرة الإحساس بالقيادة من دقائق إلى ثوانٍ — وهي أطول
دورة تكرار في تطوير ألعاب القيادة.

**احتفظ بالفكرة، غيّر التنفيذ:** الانعكاس كل `FixedUpdate` مكلف بلا داعٍ.
في Unity الحديث استخدم `OnValidate()` الذي يُستدعى تلقائياً عند التعديل في المحرر.

## دورة القيادة

### الإدخال — مُتحقَّق منه دائماً

```csharp
public struct VehicleInput
{
    public float accelerator;      // [-1, 1]
    public float steering;         // [-1, 1]
    public bool  isHandBrakeOn;

    public void Validate()
    {
        if (float.IsNaN(this.accelerator)) this.accelerator = 0f;
        if (float.IsNaN(this.steering))    this.steering    = 0f;
        this.accelerator = Mathf.Clamp(this.accelerator, -1f, 1f);
        this.steering    = Mathf.Clamp(this.steering,    -1f, 1f);
    }
}

public VehicleInput Input
{
    get => m_input;
    set { m_input = value; m_input.Validate(); }   // ← لا مفرّ من التحقق
}
```

التحقق في الـ setter لا في مكان الاستخدام. هذا **حاجز أمني للشبكة**:
عميل خبيث يرسل `steering = NaN` سيصيب الـ Rigidbody بـ NaN فتختفي
المركبة إلى اللانهاية وتتلف حالة الفيزياء. راجع [05](05-networking.md).

### العجلة

```csharp
public class Wheel
{
    public WheelAlignment Alignment;    // أعلام: Left|Right|Front|Mid|Rear
    public bool IsFront => (Alignment & WheelAlignment.Front) == WheelAlignment.Front;
    // ...
    public Transform Parent;            // نقطة التعليق
    public Transform Child;             // شبكة العجلة (تدور بصرياً)
    public WheelCollider Collider;
    public Wheel Complement;            // العجلة المقابلة على نفس المحور
    public float Travel { get; private set; }
}
```

فصل `Parent` عن `Child` مهم: التعليق يحرّك `Parent`، ودوران العجلة
البصري يُطبَّق على `Child`. خلطهما يجعل العجلة تدور حول محور خاطئ.

### التوزيع على العجلات

ثلاث دوال صغيرة تحوّل الإدخال إلى قيم لكل عجلة:

```csharp
private float DriveBias(Wheel wheel) => HandlingData.TransmissionDriveType switch
{
    DriveType.Forward => wheel.IsFront ? 1f : 0f,
    DriveType.Rear    => wheel.IsRear  ? 1f : 0f,
    _                 => 1f,                        // دفع رباعي
};

private bool ShouldSteer(Wheel wheel) => wheel.IsFront;

private float BrakeBias(Wheel wheel) => wheel.IsFront
    ? 1f - HandlingData.BrakeBias
    : wheel.IsRear ? HandlingData.BrakeBias : .5f;
```

### الحلقة نفسها

```csharp
void UpdateWheelsPhysics()
{
    Vector3 velocity = this.Velocity;

    // كشف اتجاه الحركة الفعلي
    float movementSign = 1f;
    if (velocity == Vector3.zero) movementSign = 0f;
    else if (Vector3.Angle(velocity, this.transform.forward) > 90f) movementSign = -1f;

    float acc   = m_input.accelerator;
    float brake = m_input.isHandBrakeOn ? 1f : 0f;

    // ★ الدفع عكس اتجاه الحركة = فرملة، لا رجوع للخلف
    if (acc != 0f && movementSign != 0f && Mathf.Sign(movementSign) != Mathf.Sign(acc))
    {
        acc = 0f;
        brake = 1f;
    }

    foreach (var wheel in _wheels)
    {
        if (ShouldSteer(wheel))
            wheel.Collider.steerAngle = HandlingData.SteeringLock * m_input.steering;

        wheel.Collider.motorTorque = acc * HandlingData.TransmissionEngineAccel
                                   * vals.AccelerationScale * DriveBias(wheel);

        wheel.Collider.brakeTorque = brake * HandlingData.BrakeDecel
                                   * vals.BreakingScale * BrakeBias(wheel);

        if (wheel.Complement != null) wheel.UpdateTravel();
    }
}
```

السطر المُعلَّم بـ ★ هو التفصيل الذي يفصل بين قيادة تبدو صحيحة وقيادة
تبدو خاطئة: الضغط على الرجوع أثناء التقدّم يجب أن **يفرمل**، لا أن يعكس
عزم المحرك فوراً. هذا سلوك كل لعبة سباق تقريباً، ونادراً ما يُنفَّذ من أول مرة.

## مانع الانقلاب (Anti-roll)

`WheelCollider` في Unity ينتج مركبات تنقلب بسهولة مزعجة عند الانعطاف.
الحل القياسي — قضيب مانع للانقلاب — منفَّذ هنا في 12 سطراً:

```csharp
void AddAntiRollForceToRigidBody()
{
    foreach (var wheel in _wheels.Where(x => x.Complement != null))
    {
        if (wheel.Travel == wheel.Complement.Travel) continue;
        if (!wheel.Collider.isGrounded) continue;

        var force = (wheel.Complement.Travel - wheel.Travel) * VConsts.Instance.AntiRollScale;
        _rigidBody.AddForceAtPosition(wheel.Parent.transform.up * force, wheel.Parent.position);
    }
}
```

و `Travel` هو ضغط التعليق مُطبَّعاً في المجال [0, 1]:

```csharp
public void UpdateTravel()
{
    Travel = 1f;                          // 1 = العجلة في الهواء
    if (Collider.GetGroundHit(out WheelHit hit))
        Travel = (-Parent.transform.InverseTransformPoint(hit.point).y - Collider.radius)
                 / Collider.suspensionDistance;
    }
```

الفكرة: كلما زاد الفرق في الضغط بين عجلتي محور واحد، زادت القوة التي
تعيد المركبة إلى الاستواء. **انسخ هذا حرفياً** — هو 12 سطراً ويحلّ
أشهر مشكلة في `WheelCollider`.

## من يشغّل الفيزياء؟

```csharp
private void PhysicsFixedUpdate()
{
    if (m_isServer || (this.IsControlledByLocalPlayer && VehicleManager.Instance.controlWheelsOnLocalPlayer))
        this.UpdateWheelsPhysics();

    if (m_isServer)
        this.AddAntiRollForceToRigidBody();
}
```

وعلى العملاء غير المتحكّمين:

```csharp
if (Net.NetStatus.IsClientOnly)
{
    _rigidBody.useGravity      = false;
    _rigidBody.detectCollisions = false;    // لا محاكاة — استقبال المواضع فقط
}
```

هذا حلٌّ وسط: اللاعب المحلي يحاكي عجلاته بنفسه (استجابة فورية للإدخال)،
لكن الخادم هو مصدر الحقيقة النهائي. المشروع نفسه يعترف في
`Docs/Multiplayer.md` بأن هذا لا يزال مهزوزاً:

> **vehicle syncing is too laggy** — local player must control the rigid body ;
> server will validate position/rotation/velocity changes, and correct them if needed

## ما نأخذه لـ Master-of-losers

**انسخ حرفياً:**
- `AddAntiRollForceToRigidBody()` + `Wheel.UpdateTravel()` — 20 سطراً، قيمة عالية جداً.
- منطق "الدفع المعاكس = فرملة".
- `VehicleInput.Validate()` — حاجز أمني ضروري لأي لعبة شبكية.
- فصل `Parent` / `Child` للعجلة.

**أعِد بناءه:**
- `Handling` → `ScriptableObject` بحقول مسمّاة بدل `[Column(n)]`.
- `VehiclePhysicsConstants` → احتفظ بفكرة طبقة المعايرة، لكن استخدم
  `OnValidate()` بدل مراقبة الحقول بالانعكاس.

**تجاهل:**
- `Vehicle_Spawning.cs` (780 سطر) — كله بناء المركبة من نماذج GTA
  واستنتاج العجلات من أسماء العُقد. مع نماذجنا الخاصة، اربط العجلات
  في الـ prefab مباشرة.
- `Vehicle_Radio.cs` — خاص بمحطات راديو GTA.

**نقطة قرار مبكرة:** `WheelCollider` كافٍ لألعاب لا تدور القيادة حول
دقّتها الفيزيائية. إن كانت القيادة هي جوهر لعبتك، فكّر في نموذج
raycast مخصّص من البداية — التحويل لاحقاً مؤلم.
