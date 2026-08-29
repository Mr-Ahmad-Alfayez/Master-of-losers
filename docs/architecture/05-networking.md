# 05 — طبقة الشبكة

`Assets/Scripts/Networking/` — 20 ملفاً، حوالي 2,400 سطر، فوق
[Mirror](https://mirror-networking.com/) (نسخة مقلَّمة: `Assets/MirrorLite`).

> **اقرأ هذه الوثيقة قبل كتابة أي سطر من منطق اللعب.**
> الشبكة ليست ميزة تُضاف لاحقاً — هي قيد يشكّل كل قرار معماري آخر.
> تحويل لعبة أحادية إلى شبكية هو أغلى إعادة كتابة ممكنة في هذا النوع من المشاريع.

## نموذج السلطة: خادم موثوق (Authoritative Server)

القاعدة موجودة حرفياً في كل دالة تقريباً في المشروع:

```csharp
protected virtual void UpdateMovement()
{
    if (m_isServer)              // ← منطق اللعب يعمل على الخادم فقط
        m_ped.UpdateMovement();
}
```

هذا الشرط يتكرر مئات المرات. النتيجة معمارية واضحة:

```
العميل                             الخادم
──────                             ──────
يقرأ الإدخال            ──Cmd──▶   يطبّق الإدخال على الشخصية
                                   يشغّل آلة الحالات
                                   يشغّل الفيزياء
يعرض النتيجة            ◀─SyncVar─ ينشر الحالة
يشغّل الأنيميشن والكاميرا
```

العميل **لا يقرّر شيئاً**. حتى تبديل السلاح يمرّ بالخادم:

```csharp
public virtual void OnNextWeaponButtonPressed()
{
    if (m_isServer)
        m_ped.WeaponHolder.SwitchWeapon(true);          // الخادم: نفّذ
    else if (m_shouldSendButtonEvents)
        PedSync.Local.OnNextWeaponButtonPressed();      // العميل: اطلب
}
```

هذا النمط — `if (server) do else request` — هو العمود الفقري للتصميم كله.
كل حالة في آلة الحالات تكتبه صراحةً.

## ثلاث قنوات مزامنة، لكل غرضه

### 1. أوامر الإدخال (Commands) — عميل ← خادم

```csharp
// PedSync.cs
public void SendInput(bool isWalkOn, bool isRunOn, bool isSprintOn, Vector3 movementInput,
    bool isJumpOn, Vector3 heading, Vector3 aimDir, Vector3 firePos, Vector3 fireDir,
    bool isAimOn, bool isFireOn)
    => this.CmdSendingInput(/* ... */);

[Command]
void CmdSendingInput(/* ... */)
{
    Ped ped = m_ped;
    ped.IsWalkOn   = isWalkOn;
    ped.Movement   = movementInput;
    ped.Heading    = heading;
    ped.IsFireOn   = isFireOn;
    // ...
}
```

**نقطة أساسية:** المُرسَل هو **نيّة** (`IsRunOn = true`) لا **نتيجة**
(`position = ...`). هذا هو الفرق بين لعبة يمكن حمايتها من الغش ولعبة
مستحيلة الحماية. العميل يقول "أريد الركض"، والخادم يقرّر إن كان يستطيع
وإلى أين يصل.

الإدخال مُخنوق بفاصل زمني، لا يُرسل كل إطار:

```csharp
m_timeSinceSentInput += Time.unscaledDeltaTime;
if (m_timeSinceSentInput >= m_inputSendInterval)
{
    m_timeSinceSentInput = 0f;
    PedSync.Local.SendInput();
}
```

استخدام `unscaledDeltaTime` مقصود: معدّل الشبكة يجب ألا يتأثر بـ `Time.timeScale`
(الإيقاف المؤقت، الحركة البطيئة).

### 2. متغيّرات المزامنة (SyncVars) — خادم ← كل العملاء

```csharp
[SyncVar] Vector3 m_net_movementInput;
[SyncVar] Vector3 m_net_heading;
[SyncVar] float   m_net_health;
[SyncVar] internal Vector3 m_net_aimDir;
[SyncVar(hook = nameof(Net_OnIdChanged))]     int m_net_pedId = -1;
[SyncVar(hook = nameof(Net_OnStateChanged))]  string m_net_state = "";
[SyncVar(hook = nameof(Net_OnWeaponChanged))] int m_net_currentWeaponSlot;
```

والحلقة تكتب/تقرأ حسب الدور:

```csharp
void Update_Net()
{
    if (NetStatus.IsServer)
    {
        // ينشر: يكتب في SyncVars عند التغيّر فقط
        if (m_net_health != this.Health) m_net_health = this.Health;
        // ...
    }
    else
    {
        // يستقبل: يطبّق SyncVars — لكن ليس على شخصيته هو
        if (!this.IsControlledByLocalPlayer)
        {
            this.Movement = m_net_movementInput;
            this.Heading  = m_net_heading;
        }
        this.Health = m_net_health;
    }
}
```

الشرط `!IsControlledByLocalPlayer` هو تنبؤ من جانب العميل (client-side
prediction) بشكله الأبسط: شخصيتك أنت لا تُصحَّح من الخادم، فلا تشعر بتأخّر
في إدخالك. أما `Health` فيُطبَّق على الجميع بلا استثناء — لأنه معلومة
لا يجوز للعميل التنبؤ بها.

### 3. مزامنة الحالة — باسم النوع كنص

الجزء الأذكى والأكثر إثارة للجدل:

```csharp
// الخادم
string newStateName = this.CurrentState != null ? this.CurrentState.GetType().Name : "";
if (newStateName != m_net_state)
{
    byte[] data = this.CurrentState?.GetAdditionalNetworkData();
    m_net_additionalStateData = data != null ? System.Convert.ToBase64String(data) : "";
    m_net_state = newStateName;
}

// العميل
void ChangeStateBasedOnSyncData(StateSyncData newStateData)
{
    var newState = _stateContainer.States
        .FirstOrDefault(state => state.GetType().Name == newStateData.state);

    byte[] data = string.IsNullOrEmpty(newStateData.additionalData)
        ? null : System.Convert.FromBase64String(newStateData.additionalData);

    newState.OnSwitchedStateByServer(data);
}
```

مع خطّاف في كل حالة لبيانات إضافية:

```csharp
// IPedState
byte[] GetAdditionalNetworkData();              // الخادم: ماذا يحتاج العميل ليعرف؟
void   OnSwitchedStateByServer(byte[] data);    // العميل: طبّق
```

**التقييم:** الفكرة (مزامنة الحالة + حمولة اختيارية لكل حالة) ممتازة.
التنفيذ سيّئ للأداء: اسم النوع نصّاً + Base64 + بحث خطّي بمقارنة نصوص
عند كل تبديل حالة.

**نفّذها هكذا بدلاً منه:**

```csharp
[SyncVar(hook = nameof(OnStateChanged))] byte m_netStateId;

// مصفوفة ثابتة الترتيب — الفهرس هو المعرّف على السلك
static readonly Type[] s_stateTypes = { typeof(StandState), typeof(WalkState), /* ... */ };
```

بايت واحد بدل عشرات البايتات، وفهرسة مصفوفة بدل بحث نصّي. مع 34 حالة
و 100 شخصية، الفرق ملموس.

## `TransformSyncer` — مزامنة الحركة

477 سطراً لمشكلة واحدة: التحديثات تصل كل ~100ms، والعرض يجب أن يكون 60fps.

```csharp
public enum ClientUpdateType
{
    ConstantVelocity,        // الافتراضي
    Lerp,
    Slerp,
    SnapshotInterpolation,
}

public static Parameters Default => new Parameters
{
    useSmoothDeltaTime   = true,
    clientUpdateType     = ClientUpdateType.ConstantVelocity,
    lerpFactor           = 30f,
    useRigidBody         = true,
    snapshotLatency      = 0.1f,
    visualize            = false,       // ← تصحيح بصري مدمج
    maxNumVisualizations = 10,
};
```

ثلاثة دروس:

1. **لا توجد طريقة استيفاء واحدة صحيحة.** الشخصيات والمركبات والأجسام
   المقذوفة تحتاج سلوكاً مختلفاً. اجعلها قابلة للاختيار من البداية.
2. **`useSmoothDeltaTime`** — استخدام `Time.smoothDeltaTime` بدل `deltaTime`
   يقلّل الارتعاش الناتج عن تذبذب معدّل الإطارات.
3. **`visualize`** — أدوات تصحيح مدمجة في النظام نفسه، ترسم المواضع
   المستلمة من الخادم. **افعل هذا**. أخطاء الشبكة غير قابلة للتصحيح
   بالطباعة في الـ console؛ يجب أن تراها.

وهناك طابور من لقطتين:

```csharp
private SyncData m_currentSyncData;
private SyncData? m_nextSyncData = null;   // ننتقل إليها عند بلوغ الحالية
```

## التحقق من المدخلات كحاجز أمني

```csharp
public VehicleInput Input
{
    get => m_input;
    set { m_input = value; m_input.Validate(); }
}

public void Validate()
{
    if (float.IsNaN(this.accelerator)) this.accelerator = 0f;
    if (float.IsNaN(this.steering))    this.steering    = 0f;
    this.accelerator = Mathf.Clamp(this.accelerator, -1f, 1f);
    this.steering    = Mathf.Clamp(this.steering,    -1f, 1f);
}
```

فحص `NaN` ليس دفاعاً مبالغاً فيه. `NaN` واحد يدخل `Rigidbody` يُفسد حالة
الفيزياء بأكملها بشكل غير قابل للاسترجاع. وأي قيمة تأتي من العميل يجب
أن تُعامَل كمعادية. **كل** حمولة `[Command]` يجب أن تمرّ بتحقق مماثل.

## حماية الاستثناءات في كل مكان

```csharp
F.RunExceptionSafe(() => { /* ... */ });
F.InvokeEventExceptionSafe(onWeaponConductedAttack, data);
```

مبررها في `Docs/Multiplayer.md`:

> all button events' Cmds on server should be enclosed with `F.RunExceptionSafe()`

على الخادم، استثناء غير مُلتقَط في معالج أمر من عميل واحد يمكن أن يوقف
اللعبة **لكل** اللاعبين. عميل خبيث يستطيع استغلال ذلك كهجوم حجب خدمة.
هذا ليس ترفاً — هو شرط أمني.

## البنية التحتية للخوادم

| الملف | الوظيفة |
|---|---|
| `NetManager.cs` (308) | بدء/إيقاف خادم أو عميل، وضع المضيف (host) |
| `NetStatus.cs` (111) | استعلامات `IsServer` / `IsClientOnly` / `IsClientActive` |
| `MasterServerClient.cs` (140) | تسجيل الخادم في قائمة عامة |
| `NetworkDiscoveryManager.cs` | اكتشاف الخوادم في الشبكة المحلية (LAN) |
| `NetCmdLineHandler.cs` | تشغيل خادم مخصّص من سطر الأوامر (headless) |
| `SyncedServerData.cs` | إعدادات خادم مشتركة |
| `SyncedBag.cs` (176) | قاموس مزامَن عام (key-value) |

بالإضافة إلى RCON (إدارة عن بُعد) في `config.json`.

**بالنسبة لنا:** `SyncedBag` نمط مفيد — قاموس مزامَن عام يوفّر إضافة
`[SyncVar]` جديد لكل بيان حالة صغير. مناسب لبيانات نمط اللعب
(النقاط، الوقت المتبقي، حالة الجولة).

## ما نأخذه لـ Master-of-losers

**القرارات المعمارية (خذها كلها):**

1. **خادم موثوق. `if (m_isServer) ... else Request(...)` في كل مكان.**
   القرار الأهم في الوثيقة. اكتبه من اليوم الأول حتى لو كنت تختبر
   بلاعب واحد في وضع المضيف.
2. **أرسل النيّة لا النتيجة.** `IsRunOn` لا `position`.
3. **تحقّق من كل مدخل قادم من عميل** — `NaN` والحدود.
4. **`F.RunExceptionSafe` حول كل معالج أمر على الخادم.**
5. **أدوات تصحيح بصرية مدمجة** في مزامن الحركة.
6. **خنق معدّل الإرسال** بـ `unscaledDeltaTime`.

**حسّن هذا:**
- معرّف الحالة: بايت مفهرس لا اسم نوع نصّي + Base64.
- التنبؤ من جانب العميل هنا بدائي جداً (فقط "لا تصحّح شخصيتي").
  لا يوجد إعادة تشغيل (reconciliation/replay). إن كانت لعبتك تنافسية
  وسريعة، ستحتاج نموذجاً أكمل.

**اعرف حدوده:** المشروع نفسه يوثّق في `Docs/Multiplayer.md` أن مزامنة
المركبات "بطيئة جداً" و"المركبة ترتجّ على العملاء". لا تنسخ هذا الجزء
كما هو — الفكرة سليمة والضبط ناقص.
