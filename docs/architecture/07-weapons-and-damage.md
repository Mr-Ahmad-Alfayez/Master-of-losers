# 07 — الأسلحة والأضرار

`Assets/Scripts/Behaviours/Weapon.cs` (907 سطر)، `WeaponHolder.cs` (477)،
`Behaviours/Weapons/` (17 سلاحاً)، و `UGameCoreUtilities/Damageable.cs`.

## `Damageable` — عام تماماً، انسخه كما هو

الملف كله ~125 سطراً، بلا أي اعتماد على GTA أو حتى على بقية المشروع:

```csharp
public class DamageInfo
{
    public float     amount;
    public string    damageType;                  // ليس enum — مقصود
    public Transform raycastHitTransform;         // أي عظمة أُصيبت
    public Vector3   hitDirection, hitPoint, hitNormal;
    public object    attacker;                    // ليس مُنمَّطاً — مقصود
    public object    attackingPlayer;
    public object    data;                        // حمولة خاصة بنوع الضرر
}

public static class DamageType
{
    public static readonly string
        Bullet = "Bullet", Explosion = "Explosion",
        Gas = "Gas", Flame = "Flame", Melee = "Melee";
}
```

### قراران يبدوان خاطئين وهما صحيحان

**`damageType` نصّ لا `enum`:** إضافة نوع ضرر جديد من إضافة خارجية (plugin)
لا تتطلب تعديل تعداد في المحرّك. الثوابت النصّية توفّر الإكمال التلقائي
في المحرر مع إبقاء المجموعة مفتوحة. راجع [08](08-extensibility.md).

**`attacker` من نوع `object`:** يسمح بأن يكون المهاجم شخصية، أو مركبة،
أو انفجاراً، أو نظاماً بيئياً — دون أن يعرف `Damageable` عن أي منها.
المستهلك يفحص النوع عند الحاجة (`dmgInfo.GetAttackerPed()`).

### السلوك بالأحداث لا بالوراثة

```csharp
public class Damageable : MonoBehaviour
{
    [SerializeField] private float m_health = 0f;
    [SerializeField] private UnityEvent m_onDamage = new UnityEvent();
    public DamageInfo LastDamageInfo { get; private set; }

    public void Damage(DamageInfo info)
    {
        this.LastDamageInfo = info;
        F.RunExceptionSafe(() => m_onDamage.Invoke());
    }

    public void HandleDamageByDefault()          // سلوك افتراضي اختياري
    {
        this.Health -= LastDamageInfo.amount;
        if (this.Health <= 0f) Destroy(this.gameObject);
    }
}
```

`Damage()` **لا تُنقص الصحة**. تسجّل المعلومة وتُطلق الحدث. من يستمع يقرّر.
الشخصية تطبّق معامل العظام، البرميل ينفجر، الزجاج يتحطّم — كلها `Damageable`
واحد بمستمعين مختلفين، بلا وراثة وبلا `virtual`.

و `HandleDamageByDefault` تُربط في الـ Inspector عند كفاية السلوك البسيط.
هذا يجعل جعل أي كائن قابلاً للتدمير عملاً في المحرر بلا كتابة كود.

**انسخ `Damageable.cs` حرفياً.** لن تكتب أفضل منه.

## أضرار المنطقة — الحساب الصحيح

```csharp
public static void InflictDamageToObjectsInArea(
    Vector3 center, float radius, float damageAmount,
    AnimationCurve damageOverDistanceCurve, string damageType,
    object attacker = null, object attackingPlayer = null)
{
    Collider[] overlappingColliders = Physics.OverlapSphere(center, radius);

    // ★ 1: تجميع المصادمات حسب الـ Damageable الأب
    var damagables = new Dictionary<Damageable, List<Collider>>();
    foreach (var collider in overlappingColliders)
    {
        var damagable = collider.GetComponentInParent<Damageable>();
        if (damagable != null) { /* أضف إلى القائمة */ }
    }

    foreach (var pair in damagables)
    {
        // ★ 2: أقرب نقطة من كل مصادمات هذا الهدف
        float closestPointDistance = float.MaxValue;
        foreach (var collider in pair.Value)
        {
            Vector3 closestPointOnCollider = collider.ClosestPointOrBoundsCenter(center);
            float d = Vector3.Distance(center, closestPointOnCollider);
            if (d < closestPointDistance) closestPointDistance = d;
        }

        // ★ 3: منحنى قابل للتحرير، لا تخفيف خطّي
        float distanceFactor = damageOverDistanceCurve.Evaluate(
            Mathf.Clamp01(closestPointDistance / radius));

        F.RunExceptionSafe(() => pair.Key.Damage(new DamageInfo { /* ... */ }));
    }
}
```

النقاط الثلاث كلها أخطاء شائعة في التنفيذات الساذجة:

| ★ | الخطأ الشائع | ما يفعله هذا الكود |
|---|---|---|
| 1 | شخصية بـ 15 مصادم عظام تتلقّى الضرر 15 مرة | تجميع حسب `Damageable` — ضرر واحد لكل هدف |
| 2 | قياس المسافة إلى `transform.position` (مركز الشخصية) | أقرب نقطة على السطح — عملاق نصفه في نطاق الانفجار يتضرر فعلاً |
| 3 | تخفيف خطّي `1 - d/r` | `AnimationCurve` — يُضبط بصرياً في المحرر |

**انسخ هذه الدالة حرفياً أيضاً.**

## معامل الضرر حسب العظمة

```csharp
readonly Dictionary<Transform, int> m_damageLevelPerBones = new();

// عند بناء الـ ragdoll
foreach (var bone in legsAndHands)     m_damageLevelPerBones[bone] = 1;
foreach (var bone in stomachAndChest)  m_damageLevelPerBones[bone] = 2;
foreach (var bone in headAndJaw)       m_damageLevelPerBones[bone] = 3;

public float GetAmountOfDamageForBone(Transform boneTransform, float baseDamageValue)
{
    if (m_damageLevelPerBones.TryGetValue(boneTransform, out int damageLevel))
    {
        if (1 == damageLevel) return baseDamageValue * PedManager.Instance.legAndArmDamageMultiplier;
        if (2 == damageLevel) return baseDamageValue * PedManager.Instance.stomachAndChestDamageMultiplier;
        if (3 == damageLevel) return baseDamageValue * PedManager.Instance.headDamageMultiplier;
    }
    return 0f;     // ← عظمة غير مسجّلة = صفر ضرر
}
```

`return 0f` الأخيرة قرار متعمَّد: إصابة عظمة غير مصنَّفة لا تُحدث ضرراً
أصلاً. هذا يمنع أخطاء المصادمات الشاردة، لكنه أيضاً يعني أن نسيان تصنيف
عظمة يجعلها منيعة صامتاً. **صنّف كل العظام، أو اجعل الافتراضي `baseDamageValue`
بدل صفر.**

الخريطة تُبنى مرة واحدة عند إنشاء الـ ragdoll — بحث `Dictionary` واحد
لكل طلقة، لا مقارنة أسماء ولا `GetComponent`.

**بالنسبة لنا:** استبدل الأعداد 1/2/3 بـ `enum HitZone { Limb, Torso, Head }`
واجعل المعاملات في `ScriptableObject`.

## نموذج إطلاق النار

```csharp
public virtual void FireProjectile(Vector3 firePos, Vector3 fireDir, WeaponAttackParams parameters)
{
    this.LastTimeWhenFired = Time.timeAsDouble;
    F.RunExceptionSafe(() => this.PlayFireSound());

    if (this.FiresProjectile)        // صاروخ/قنبلة → جسم فيزيائي
    {
        Projectile.Create(this.ProjectilePrefab, firePos, Quaternion.LookRotation(fireDir), m_ped);
        F.InvokeEventExceptionSafe(onWeaponConductedAttack, new AttackConductedEventData(this));
        return;
    }

    // رصاص → hitscan
    var damagable = this.ProjectileRaycastForDamagable(
        firePos, fireDir, parameters, out bool attackWillBeConducted, out DamageInfo damageInfo);

    if (attackWillBeConducted && damagable != null)
        damagable.Damage(damageInfo);

    if (attackWillBeConducted)
        F.InvokeEventExceptionSafe(onWeaponConductedAttack, new AttackConductedEventData(this, damageInfo, damagable));
}
```

مساران فقط: **hitscan** للرصاص (فوري، رخيص) و**جسم مقذوف** للصواريخ.
هذا التقسيم صحيح لأغلب الألعاب.

الحدث `onWeaponConductedAttack` يُطلق **حتى عند عدم إصابة شيء** — لأن
الذكاء الاصطناعي يستمع إليه كـ"صوت طلقة". راجع [02](02-ped-ai.md).

### الـ raycast — تفصيل يستحق الانتباه

```csharp
int numHits = Physics.RaycastNonAlloc(source, dir, s_raycastHitBuffer, this.MaxRange, mask);

// "Note that the order of the results is undefined"
// - that's why we need to search for closest hit
var validHits = s_raycastHitBuffer.Take(numHits)
    .Where(h => h.collider != null && !ShouldIgnoreObjectWhenRaycasting(h.collider, parameters));

hit = validHits.Aggregate((h1, h2) => h1.distance <= h2.distance ? h1 : h2);
```

`RaycastNonAlloc` **لا يرتّب النتائج**. الافتراض بأن `[0]` هو الأقرب خطأ
صامت شائع جداً. التعليق في الكود يوثّقه صراحةً.

(الـ `s_raycastHitBuffer` ساكن لتجنّب التخصيص — لكن استخدام LINQ بعده
يعيد التخصيص. في مسار ساخن، استبدل `.Take().Where().Aggregate()` بحلقة `for`.)

### `WeaponAttackParams` — تجاهل انتقائي

```csharp
public struct WeaponAttackParams
{
    public List<int>        LayersToIgnoreWhenRaycasting { get; set; }
    public List<GameObject> GameObjectsToIgnoreWhenRaycasting { get; set; }
}
```

يحلّ مشكلتين: ألا تصيب نفسك، وألا تصيب المركبة التي تطلق من داخلها
(drive-by). التمرير كمعامل بدل حالة عامة يجعل نفس السلاح يتصرّف بشكل
مختلف حسب السياق.

## بنية الأسلحة الـ17

`Behaviours/Weapons/`: `Pistol`, `PistolSilenced`, `DesertEagle`, `Shotgun`,
`Sawnoff`, `Spas12`, `MicroUzi`, `MP5`, `Tec9`, `CountryRifle`, `SniperRifle`,
`Minigun`, `RLauncher`, `FThrower`, `Extinguisher`, `Spraycan` + `WeaponsManager`.

كل ملف صغير جداً — يرث `Weapon` ويتجاوز ما يختلف فقط. البيانات (الضرر،
المدى، المعدّل) تأتي من `weapon.dat`، لا من الكود. الصنف الفرعي موجود
للسلوك الشاذ فقط (المنفاخ يدفع، الرشاش يحتاج دوران تمهيدي).

**بالنسبة لنا:** حتى هذا زائد. `ScriptableObject` واحد لتعريف السلاح
+ صنف واحد `Weapon` + استراتيجيات للسلوك الشاذ يغطي كل شيء بلا 17 ملفاً.

## ما نأخذه لـ Master-of-losers

**انسخ حرفياً (MIT، بلا اعتماديات):**
- `UGameCoreUtilities/Damageable.cs` بكامله — `DamageInfo` + `Damageable` +
  `InflictDamageToObjectsInArea`.

**انسخ النمط:**
- خريطة `Dictionary<Transform, HitZone>` للعظام، مبنية مرة واحدة.
- حدث "الهجوم وقع" يُطلق دائماً، ليستمع إليه الـ AI كصوت.
- `WeaponAttackParams` كمعامل لا كحالة عامة.
- التعليق حول ترتيب `RaycastNonAlloc` — **تذكّره**.

**غيّر:**
- 17 صنف سلاح → `ScriptableObject` واحد لكل سلاح + صنف واحد.
- مستويات العظام 1/2/3 → `enum` + `ScriptableObject` للمعاملات.
- افتراضي `GetAmountOfDamageForBone` من `0f` إلى الضرر الأساسي.
- LINQ في مسار الـ raycast → حلقة `for`.

**اقرأ `Docs/weapons.md`** — قائمة بما لم يُنجَز بعد (إعادة التلقيم،
آثار الإصابة، decals، أضرار المركبات). هي عملياً قائمة بما ستحتاج
لبنائه بنفسك.
