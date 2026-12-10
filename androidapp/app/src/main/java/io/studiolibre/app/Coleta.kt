package io.studiolibre.app

import android.content.Context
import androidx.health.connect.client.HealthConnectClient
import androidx.health.connect.client.permission.HealthPermission
import androidx.health.connect.client.records.*
import androidx.health.connect.client.request.ReadRecordsRequest
import androidx.health.connect.client.time.TimeRangeFilter
import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.time.Duration
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.util.Locale
import kotlin.math.round
import kotlin.reflect.KClass

/**
 * Coleta pelo Health Connect, a camada de saúde do Android. Pulseiras e relógios de outras marcas (Xiaomi Mi Fitness e Zepp Life,
 * Samsung, Fitbit, Garmin e outras) gravam no Health Connect; o app só lê e envia no mesmo formato do Health Auto Export,
 * que o servidor já entende. Nunca grava no Health Connect.
 */
object Coleta {
    val tipos: List<KClass<out Record>> = listOf(
        StepsRecord::class, ActiveCaloriesBurnedRecord::class, TotalCaloriesBurnedRecord::class, DistanceRecord::class,
        FloorsClimbedRecord::class, HydrationRecord::class, HeartRateRecord::class, RestingHeartRateRecord::class,
        HeartRateVariabilityRmssdRecord::class, RespiratoryRateRecord::class, OxygenSaturationRecord::class, Vo2MaxRecord::class,
        WeightRecord::class, BloodGlucoseRecord::class, BloodPressureRecord::class, BodyTemperatureRecord::class,
        SleepSessionRecord::class, ExerciseSessionRecord::class,
    )
    /** Registro do ciclo menstrual: lido só se a pessoa autorizar; o Health Connect não tem sintomas nem estado de ânimo. */
    val tiposCiclo: List<KClass<out Record>> = listOf(
        MenstruationFlowRecord::class, IntermenstrualBleedingRecord::class, CervicalMucusRecord::class, OvulationTestRecord::class,
    )
    val permissoes: Set<String> = (tipos + tiposCiclo).map { HealthPermission.getReadPermission(it) }.toSet()

    /** Permissões extras: histórico além de 30 dias e leitura em segundo plano. Pedidas à parte, porque nem toda versão do Health Connect as oferece. */
    val extras: Set<String> = setOf("android.permission.health.READ_HEALTH_DATA_HISTORY", "android.permission.health.READ_HEALTH_DATA_IN_BACKGROUND")

    fun disponivel(c: Context) = HealthConnectClient.getSdkStatus(c) == HealthConnectClient.SDK_AVAILABLE

    private val formato = SimpleDateFormat("yyyy-MM-dd HH:mm:ss Z", Locale.US)
    private fun data(i: Instant) = formato.format(java.util.Date.from(i))
    private fun arredondar(v: Double) = round(v * 100) / 100

    private suspend fun <T : Record> ler(cli: HealthConnectClient, tipo: KClass<T>, de: Instant): List<T> {
        val saida = mutableListOf<T>()
        var pagina: String? = null
        do {
            val r = cli.readRecords(ReadRecordsRequest(tipo, TimeRangeFilter.between(de, Instant.now()), pageToken = pagina))
            saida += r.records; pagina = r.pageToken
        } while (pagina != null)
        return saida
    }

    private fun serie(nome: String, unidade: String, pontos: List<Pair<Instant, Double>>, soma: Boolean, horas: Boolean): JSONObject? {
        if (pontos.isEmpty()) return null
        val zona = ZoneId.systemDefault()
        val grupos = pontos.groupBy {
            val z = it.first.atZone(zona)
            if (horas) z.toLocalDate().atStartOfDay(zona).plusHours(z.hour.toLong()).toInstant() else z.toLocalDate().atStartOfDay(zona).toInstant()
        }
        val dados = JSONArray()
        for ((inicio, v) in grupos.toSortedMap()) {
            val qty = if (soma) v.sumOf { it.second } else v.map { it.second }.average()
            dados.put(JSONObject().put("date", data(inicio)).put("qty", arredondar(qty)))
        }
        return JSONObject().put("name", nome).put("units", unidade).put("data", dados)
    }

    /** Lê os últimos [dias] dias e devolve {metrics, workouts} no formato do Health Auto Export v2. */
    suspend fun ler(c: Context, dias: Int = 3): JSONObject {
        val cli = HealthConnectClient.getOrCreate(c)
        val de = LocalDate.now().minusDays((dias - 1).toLong()).atStartOfDay(ZoneId.systemDefault()).toInstant()
        val metricas = JSONArray()
        fun add(o: JSONObject?) { if (o != null) metricas.put(o) }

        add(serie("step_count", "count", ler(cli, StepsRecord::class, de).map { it.startTime to it.count.toDouble() }, true, true))
        add(serie("active_energy", "kcal", ler(cli, ActiveCaloriesBurnedRecord::class, de).map { it.startTime to it.energy.inKilocalories }, true, true))
        add(serie("basal_energy_burned", "kcal", ler(cli, TotalCaloriesBurnedRecord::class, de).map { it.startTime to it.energy.inKilocalories }, true, true))
        add(serie("walking_running_distance", "km", ler(cli, DistanceRecord::class, de).map { it.startTime to it.distance.inKilometers }, true, true))
        add(serie("flights_climbed", "count", ler(cli, FloorsClimbedRecord::class, de).map { it.startTime to it.floors }, true, true))
        add(serie("dietary_water", "mL", ler(cli, HydrationRecord::class, de).map { it.startTime to it.volume.inMilliliters }, true, true))
        add(serie("resting_heart_rate", "count/min", ler(cli, RestingHeartRateRecord::class, de).map { it.time to it.beatsPerMinute.toDouble() }, false, false))
        add(serie("heart_rate_variability", "ms", ler(cli, HeartRateVariabilityRmssdRecord::class, de).map { it.time to it.heartRateVariabilityMillis }, false, false))
        add(serie("respiratory_rate", "count/min", ler(cli, RespiratoryRateRecord::class, de).map { it.time to it.rate }, false, false))
        add(serie("blood_oxygen_saturation", "%", ler(cli, OxygenSaturationRecord::class, de).map { it.time to it.percentage.value }, false, false))
        add(serie("vo2_max", "ml/(kg*min)", ler(cli, Vo2MaxRecord::class, de).map { it.time to it.vo2MillilitersPerMinuteKilogram }, false, false))
        add(serie("weight_body_mass", "kg", ler(cli, WeightRecord::class, de).map { it.time to it.weight.inKilograms }, false, false))
        add(serie("blood_glucose", "mg/dL", ler(cli, BloodGlucoseRecord::class, de).map { it.time to it.level.inMilligramsPerDeciliter }, false, true))
        add(serie("body_temperature", "degC", ler(cli, BodyTemperatureRecord::class, de).map { it.time to it.temperature.inCelsius }, false, true))

        val fc = ler(cli, HeartRateRecord::class, de).flatMap { r -> r.samples.map { it.time to it.beatsPerMinute.toDouble() } }
        if (fc.isNotEmpty()) {
            val dadosFc = JSONArray()
            for ((h, v) in fc.groupBy { it.first.atZone(ZoneId.systemDefault()).toLocalDate().atStartOfDay(ZoneId.systemDefault()).plusHours(it.first.atZone(ZoneId.systemDefault()).hour.toLong()).toInstant() }.toSortedMap()) {
                val vals = v.map { it.second }
                dadosFc.put(JSONObject().put("date", data(h)).put("Min", vals.min()).put("Avg", arredondar(vals.average())).put("Max", vals.max()))
            }
            metricas.put(JSONObject().put("name", "heart_rate").put("units", "count/min").put("data", dadosFc))
        }

        val pressao = ler(cli, BloodPressureRecord::class, de)
        if (pressao.isNotEmpty()) {
            val d = JSONArray()
            pressao.groupBy { it.time.atZone(ZoneId.systemDefault()).toLocalDate() }.toSortedMap().forEach { (dia, l) ->
                d.put(JSONObject().put("date", data(dia.atStartOfDay(ZoneId.systemDefault()).toInstant()))
                    .put("systolic", arredondar(l.map { it.systolic.inMillimetersOfMercury }.average()))
                    .put("diastolic", arredondar(l.map { it.diastolic.inMillimetersOfMercury }.average())))
            }
            metricas.put(JSONObject().put("name", "blood_pressure").put("units", "mmHg").put("data", d))
        }

        val sono = ler(cli, SleepSessionRecord::class, de.minus(Duration.ofDays(1)))
        if (sono.isNotEmpty()) {
            val noites = JSONArray()
            for (s in sono) {
                fun horas(vararg fases: Int) = s.stages.filter { it.stage in fases }.sumOf { Duration.between(it.startTime, it.endTime).seconds } / 3600.0
                val profundo = horas(SleepSessionRecord.STAGE_TYPE_DEEP)
                val rem = horas(SleepSessionRecord.STAGE_TYPE_REM)
                val leve = horas(SleepSessionRecord.STAGE_TYPE_LIGHT)
                val indef = horas(SleepSessionRecord.STAGE_TYPE_SLEEPING)
                var total = profundo + rem + leve + indef
                val cama = Duration.between(s.startTime, s.endTime).seconds / 3600.0
                if (s.stages.isEmpty()) total = cama
                val acordado = horas(SleepSessionRecord.STAGE_TYPE_AWAKE, SleepSessionRecord.STAGE_TYPE_AWAKE_IN_BED)
                noites.put(JSONObject()
                    .put("date", data(s.endTime.atZone(ZoneId.systemDefault()).toLocalDate().atStartOfDay(ZoneId.systemDefault()).toInstant()))
                    .put("sleepStart", data(s.startTime)).put("sleepEnd", data(s.endTime))
                    .put("totalSleep", arredondar(total)).put("deep", arredondar(profundo)).put("rem", arredondar(rem))
                    .put("core", arredondar(leve)).put("inBed", arredondar(cama)).put("awake", arredondar(acordado)))
            }
            metricas.put(JSONObject().put("name", "sleep_analysis").put("units", "hr").put("data", noites))
        }

        val treinos = JSONArray()
        for (t in ler(cli, ExerciseSessionRecord::class, de)) {
            treinos.put(JSONObject().put("name", nomeDoTreino(t.exerciseType)).put("start", data(t.startTime)).put("end", data(t.endTime))
                .put("duration", Duration.between(t.startTime, t.endTime).seconds))
        }
        val saida = JSONObject().put("metrics", metricas).put("workouts", treinos)
        val ciclo = lerCiclo(cli, de)
        if (ciclo.length() > 0) saida.put("cycleTracking", ciclo)
        return saida
    }

    /** Fluxo, sangramento fora do período, muco cervical e teste de ovulação, no formato do Health Auto Export. Cada tipo é lido sozinho: sem permissão, fica de fora. */
    private suspend fun lerCiclo(cli: HealthConnectClient, de: Instant): JSONArray {
        val saida = JSONArray()
        fun add(nome: String, quando: Instant, valor: String) { saida.put(JSONObject().put("name", nome).put("start", data(quando)).put("value", valor)) }
        try {
            ler(cli, MenstruationFlowRecord::class, de).forEach {
                val v = when (it.flow) { MenstruationFlowRecord.FLOW_LIGHT -> "Leve"; MenstruationFlowRecord.FLOW_MEDIUM -> "Médio"; MenstruationFlowRecord.FLOW_HEAVY -> "Intenso"; else -> "Não especificado" }
                add("Fluxo menstrual", it.time, v)
            }
        } catch (_: Exception) { }
        try { ler(cli, IntermenstrualBleedingRecord::class, de).forEach { add("Sangramento fora do período", it.time, "Não especificado") } } catch (_: Exception) { }
        try {
            ler(cli, CervicalMucusRecord::class, de).forEach {
                val v = when (it.appearance) { CervicalMucusRecord.APPEARANCE_DRY -> "Seco"; CervicalMucusRecord.APPEARANCE_STICKY -> "Pegajoso"; CervicalMucusRecord.APPEARANCE_CREAMY -> "Cremoso"
                    CervicalMucusRecord.APPEARANCE_WATERY -> "Aquoso"; CervicalMucusRecord.APPEARANCE_EGG_WHITE -> "Clara de ovo"; else -> "" }
                if (v.isNotEmpty()) add("Muco cervical", it.time, v)
            }
        } catch (_: Exception) { }
        try {
            ler(cli, OvulationTestRecord::class, de).forEach {
                val v = when (it.result) { OvulationTestRecord.RESULT_NEGATIVE -> "Negativo"; OvulationTestRecord.RESULT_POSITIVE, OvulationTestRecord.RESULT_HIGH -> "Pico de hormônio luteinizante"
                    OvulationTestRecord.RESULT_INCONCLUSIVE -> "Indeterminado"; else -> "" }
                if (v.isNotEmpty()) add("Teste de ovulação", it.time, v)
            }
        } catch (_: Exception) { }
        return saida
    }

    private fun nomeDoTreino(tipo: Int): String = when (tipo) {
        ExerciseSessionRecord.EXERCISE_TYPE_WALKING -> "Walking"
        ExerciseSessionRecord.EXERCISE_TYPE_RUNNING -> "Running"
        ExerciseSessionRecord.EXERCISE_TYPE_BIKING -> "Cycling"
        ExerciseSessionRecord.EXERCISE_TYPE_SWIMMING_POOL, ExerciseSessionRecord.EXERCISE_TYPE_SWIMMING_OPEN_WATER -> "Swimming"
        ExerciseSessionRecord.EXERCISE_TYPE_HIKING -> "Hiking"
        ExerciseSessionRecord.EXERCISE_TYPE_YOGA -> "Yoga"
        ExerciseSessionRecord.EXERCISE_TYPE_STRENGTH_TRAINING -> "Traditional Strength Training"
        else -> "Other"
    }

    /** Lê, guarda no banco do aparelho e, se o servidor responder, envia a ele também. Devolve o texto de resultado para a tela. */
    suspend fun sincronizar(c: Context, silencioso: Boolean = false): String {
        if (!disponivel(c)) return "O Health Connect não está disponível neste aparelho. Instale ou atualize o Health Connect na Google Play."
        val cli = HealthConnectClient.getOrCreate(c)
        if (!cli.permissionController.getGrantedPermissions().containsAll(permissoes.take(1))) return "Autorize a leitura do Health Connect para coletar os dados."
        BancoLocal.iniciar(c)
        try { BancoLocal.carregarHistorico(c) } catch (_: Exception) { }
        val dados = ler(c, 3)
        if (dados.getJSONArray("metrics").length() == 0) return "Não há dados de saúde para coletar. Confira se o app da sua pulseira ou relógio está sincronizando com o Health Connect."
        BancoLocal.ingerir(c, dados)
        Avisos.registrarSucesso(c)
        if (silencioso) return "Dados coletados."
        return try { Painel.coletar(c, dados); "Dados coletados." } catch (_: Exception) { "Dados coletados e guardados neste aparelho." }
    }
}
