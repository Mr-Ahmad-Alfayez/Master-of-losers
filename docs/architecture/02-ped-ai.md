# 02 — الذكاء الاصطناعي للشخصيات

`Assets/Scripts/Behaviours/PedAI/` — 9 ملفات، حوالي 1,500 سطر.

## الفكرة المعمارية الأساسية: آلتا حالات متراكبتان

هذا أذكى قرار في المشروع كله ويستحق النسخ حرفياً.

```
PedAI          ── آلة حالات "النية"    (ماذا أريد؟)   Idle, WalkAround, Chase, Follow, Escape
    ↓ يكتب في حقول الإدخال
Ped            ── آلة حالات "التنفيذ"  (كيف أفعله؟)   Stand, Walk, Run, Aim, Fire, ...
```

الـ AI **لا يستدعي** `ped.SwitchState<RunState>()` أبداً. بدلاً من ذلك يضبط
نفس حقول الإدخال التي يضبطها اللاعب البشري:

```csharp
// PedAI.Update()
void Update()
{
    if (NetStatus.IsServer)
    {
        this.MyPed.ResetInput();          // يمسح إدخال الإطار السابق
        // ... ثم الحالة تكتب: IsRunOn, Movement, Heading, IsAimOn, IsFireOn
        this.CurrentState.UpdateState();
    }
}
```

**النتيجة العملية:** الشخصية التي يتحكم بها الذكاء الاصطناعي تسلك نفس مسار
الكود بالضبط الذي تسلكه شخصية اللاعب — نفس الفيزياء، نفس الأنيميشن،
نفس قيود التبديل الزمنية. لا يوجد "مسار للـ AI" و"مسار للاعب" يتباعدان
مع الوقت. أي خلل تصلحه في الحركة يُصلح للطرفين معاً.

هذا أيضاً يجعل تبديل التحكم مجانياً: احذف `PedAI` وأضف `PlayerController`
على نفس الكائن، فيصبح الـ NPC قابلاً للعب.

## ترددان مختلفان للتحديث

```csharp
private float _timeSinceUpdatedStateOn2Seconds = 0f;

void Update()
{
    _timeSinceUpdatedStateOn2Seconds += Time.deltaTime;
    if (_timeSinceUpdatedStateOn2Seconds >= 2f)
    {
        _timeSinceUpdatedStateOn2Seconds = 0f;
        this.CurrentState.UpdateState2Seconds();   // القرارات الغالية
    }

    this.CurrentState.UpdateState();               // كل إطار
}
```

| التردد | ما يوضع فيه | مثال |
|---|---|---|
| كل إطار | تعديلات مستمرة رخيصة | تحديث وجهة الحركة، تتبّع الهدف بالتصويب |
| كل ثانيتين | قرارات غالية أو غير عاجلة | `ChooseBestWeapon()`، البحث عن هدف جديد، إعادة تقييم المسار |

اختيار السلاح مثلاً يمرّ على قائمة مرتّبة بالأولوية — لا داعي لفعله 60 مرة في الثانية:

```csharp
// ChaseState.cs
private static int[] s_weaponSlotsOrdered = {
    WeaponSlot.Machine, WeaponSlot.Submachine, WeaponSlot.Rifle,
    WeaponSlot.Heavy,   WeaponSlot.Shotgun,    WeaponSlot.Pistol,
};

public override void UpdateState2Seconds() { this.ChooseBestWeapon(); /* ... */ }
```

**بالنسبة لنا:** هذا نمط تحجيم أساسي. مع 200 شخصية على الشاشة، الفرق بين
تشغيل منطق القرار 60Hz و 0.5Hz هو الفرق بين لعبة تعمل ولعبة لا تعمل.
يمكن تحسينه أكثر بتوزيع الشخصيات على إطارات مختلفة (time-slicing) بدل
تحديثها كلها في نفس الإطار.

## الإدراك بالأحداث لا بالاستقصاء

الـ AI لا يفحص محيطه كل إطار بحثاً عن أحداث. يشترك في أحداث ساكنة عامة:

```csharp
private void OnEnable()
{
    Ped.onDamaged                 += OnPedDamaged;
    Vehicle.onDamaged             += OnVehicleDamaged;
    Weapon.onWeaponConductedAttack += OnWeaponConductedAttack;
}
```

ثم يوجّهها إلى الحالة النشطة، مع تمييز مهم بين "أنا تضررت" و"غيري تضرر":

```csharp
private void OnPedDamaged(Ped hitPed, DamageInfo dmgInfo, Ped.DamageResult dmgResult)
{
    if (this.MyPed == hitPed)
    {
        this.CurrentState.OnMyPedDamaged(dmgInfo, dmgResult);
        return;
    }
    this.CurrentState.OnOtherPedDamaged(hitPed, dmgInfo, dmgResult);
}
```

الواجهة الكاملة للأحداث في `BaseState`:

| الحدث | المعنى |
|---|---|
| `OnMyPedDamaged` | أنا أُصبت |
| `OnOtherPedDamaged` | رأيت شخصاً آخر يُصاب |
| `OnVehicleDamaged` | مركبة تضررت |
| `OnWeaponConductedAttack` | **سمعت** طلقة (مرشّحة بالمسافة) |
| `OnUnderAim` | أحدهم يصوّب نحوي |
| `OnRecruit` | أحدهم يحاول تجنيدي |

`OnWeaponConductedAttack` هو نموذج "السمع" — ومرشّح بمسافة قابلة للضبط:

```csharp
if (data.Weapon.transform.Distance(_ped.transform.position) > PedManager.Instance.AIWeaponHearingDistance)
    return;
```

## ردّ الفعل يعتمد على "الشخصية"

نفس الحدث يُنتج سلوكاً مختلفاً حسب نوع الشخصية:

```csharp
// IdleState.HandleOnMyPedDamaged
if (hitPed.PedDef.DefaultType.IsCriminal() ||
    hitPed.PedDef.DefaultType.IsCop() ||
    hitPed.PedDef.DefaultType.IsGangMember())
{
    if (_pedAI.StateContainer.GetStateOrThrow<ChaseState>().CanStartChasing())
        _pedAI.StartChasing();      // يقاتل
    else
        _pedAI.StartEscaping();     // بلا سلاح → يهرب
}
else
    _pedAI.StartEscaping();         // مدني → يهرب دائماً
```

وعند سماع طلقة: الشرطي يضيف المهاجم لقائمة الأعداء، المجرم يتجاهل،
المدني يهرب.

**بالنسبة لنا:** استبدل `PedestrianType` (وهو تعداد من ملفات GTA) بـ
`ScriptableObject` خاص بنا يحمل سمات السلوك:

```csharp
[CreateAssetMenu(menuName = "MasterOfLosers/Character Archetype")]
public class CharacterArchetype : ScriptableObject
{
    public float hearingDistance = 40f;
    public float bravery = 0.5f;          // احتمال القتال بدل الهرب
    public bool  respondsToRecruitment;
    public bool  attacksOnSight;
}
```

بهذا يصبح ضبط سلوك الشخصيات عملاً في المحرر لا في الكود.

## الحالات الخمس

| الحالة | الدور | ملاحظات |
|---|---|---|
| `IdleState` | 85 سطر | حالة البداية — تنتقل فوراً إلى `WalkAroundState`. دورها الحقيقي هو استقبال الأحداث وتحديد رد الفعل الأول |
| `WalkAroundState` | 160 سطر | تجوّل على عُقد المسارات (path nodes) |
| `ChaseState` | 241 سطر | مطاردة وقتال: اختيار السلاح، الاقتراب للمدى، إطلاق النار بانحراف عشوائي |
| `FollowState` | 387 سطر — الأضخم | مرافقة لاعب: يشمل ركوب المركبات معه، الحفاظ على التشكيل، القتال دفاعاً عنه |
| `EscapeState` | 57 سطر | الهروب |

كل الحالات تشترك في `List<Ped> EnemyPeds` واحدة على مستوى `PedAI` — أي أن
قائمة الأعداء تبقى محفوظة عبر تبديل الحالات.

### دقّة التصويب المتعمَّد

`UpdateAttackParams` في `ChaseState` يضيف انحرافاً عشوائياً يتغيّر كل ثانية:

```csharp
public class UpdateAttackParams
{
    public bool wasInRange;
    public double timeWhenAddedFireOffset;
    public float timeUntilOffsetChanges = 1f;
    public Vector3 newFireOffset;
}
```

بدون هذا يكون الـ AI مصوّباً مثالياً وقاتلاً بشكل غير ممتع. الانحراف الثابت
لمدة ثانية (لا العشوائي كل إطار) يجعل الرصاص يتجمّع في نمط بدل أن يرتعش
عشوائياً — وهذا يبدو أطبع بكثير.

## الحركة والمسارات

يستخدم `NavMeshAgent` القياسي في Unity، مغلَّفاً بـ `MovementAgent`
(في `UGameCoreUtilities`) الذي يحوّل الوجهة إلى متجه إدخال حركة.

نظام المسارات (`PathNode`) مأخوذ من ملفات GTA لكن الفكرة عامة:

```csharp
public static Vector3 GetMoveDestinationBasedOnTargetNode(PathNode targetNode)
{
    Vector2 offset = Random.insideUnitCircle * targetNode.PathWidth / 2f * 0.9f;
    return targetNode.Position + offset.ToVec3XZ();
}
```

الإزاحة العشوائية داخل عرض المسار تمنع كل الشخصيات من السير على نفس
الخط تماماً — تفصيل صغير بأثر بصري كبير.

وهناك حماية من الاستدعاء المتكرر المكلف:

```csharp
public static void FindClosestWalkableNode(PathMovementData data, Vector3 position, float radius = 200f)
{
    if (Time.timeAsDouble - data.timeWhenAttemptedToFindClosestNode < 2f)
        return;   // لا تحاول كل إطار
    // ...
}
```

## ما نأخذه لـ Master-of-losers

1. **آلتا الحالات المتراكبتان** — الأهم على الإطلاق. اجعل الـ AI يكتب في
   إدخال الشخصية، لا يستدعي حالاتها.
2. **`UpdateState2Seconds`** — افصل القرارات الغالية عن التحديث الإطاري.
   وأضِف عليه توزيعاً على الإطارات (time-slicing) الذي يفتقده الأصل.
3. **الإدراك بالأحداث** — أحداث ساكنة + ترشيح بالمسافة، بدل `OverlapSphere`
   كل إطار.
4. **الانحراف المتعمَّد في التصويب** — ثابت لمدة ~1 ثانية، لا عشوائي كل إطار.
5. **استبدل** `PedestrianType` بـ `ScriptableObject` للسمات السلوكية.
6. **تجاهل** نظام `PathNode` تماماً إن كان `NavMesh` القياسي يكفيك —
   عُقد المسارات في GTA موجودة لأن NavMesh لم يكن متاحاً وقت تصميم اللعبة الأصلية.
