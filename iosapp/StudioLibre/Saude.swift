import Foundation
import HealthKit

/// Leitura do app Saúde. Só lê; nunca grava no app Saúde.
final class Saude {
    static let compartilhado = Saude()

    private let loja = HKHealthStore()
    private var observadores: [HKObserverQuery] = []

    var disponivel: Bool { HKHealthStore.isHealthDataAvailable() }

    // Tipos quantitativos lidos, no mesmo vocabulário do Health Auto Export, que o StudioLibre já entende.
    private let acumulados: [(HKQuantityTypeIdentifier, String, HKUnit, String)] = [
        (.stepCount, "step_count", .count(), "count"),
        (.activeEnergyBurned, "active_energy", .kilocalorie(), "kcal"),
        (HKQuantityTypeIdentifier(rawValue: "HKQuantityTypeIdentifierBasalEnergyBurned"), "basal_energy_burned", .kilocalorie(), "kcal"),
        (HKQuantityTypeIdentifier(rawValue: "HKQuantityTypeIdentifierFlightsClimbed"), "flights_climbed", .count(), "count"),
        (HKQuantityTypeIdentifier(rawValue: "HKQuantityTypeIdentifierDistanceWalkingRunning"), "walking_running_distance", .meterUnit(with: .kilo), "km"),
        (HKQuantityTypeIdentifier(rawValue: "HKQuantityTypeIdentifierAppleExerciseTime"), "apple_exercise_time", .minute(), "min"),
        (HKQuantityTypeIdentifier(rawValue: "HKQuantityTypeIdentifierTimeInDaylight"), "time_in_daylight", .minute(), "min"),
        (HKQuantityTypeIdentifier(rawValue: "HKQuantityTypeIdentifierDietaryWater"), "dietary_water", HKUnit.literUnit(with: .milli), "mL"),
    ]
    private let medios: [(HKQuantityTypeIdentifier, String, HKUnit, String, Double)] = [
        (.restingHeartRate, "resting_heart_rate", HKUnit.count().unitDivided(by: .minute()), "count/min", 1),
        (.heartRateVariabilitySDNN, "heart_rate_variability", .secondUnit(with: .milli), "ms", 1),
        (.respiratoryRate, "respiratory_rate", HKUnit.count().unitDivided(by: .minute()), "count/min", 1),
        (.oxygenSaturation, "blood_oxygen_saturation", .percent(), "%", 100),
        (HKQuantityTypeIdentifier(rawValue: "HKQuantityTypeIdentifierWalkingHeartRateAverage"), "walking_heart_rate_average", HKUnit.count().unitDivided(by: .minute()), "count/min", 1),
        (HKQuantityTypeIdentifier(rawValue: "HKQuantityTypeIdentifierVO2Max"), "vo2_max", HKUnit.literUnit(with: .milli).unitDivided(by: HKUnit.gramUnit(with: .kilo).unitMultiplied(by: .minute())), "ml/(kg*min)", 1),
        (HKQuantityTypeIdentifier(rawValue: "HKQuantityTypeIdentifierWalkingSpeed"), "walking_speed", HKUnit.meterUnit(with: .kilo).unitDivided(by: .hour()), "km/hr", 1),
        (HKQuantityTypeIdentifier(rawValue: "HKQuantityTypeIdentifierWalkingStepLength"), "walking_step_length", .meterUnit(with: .centi), "cm", 1),
        (HKQuantityTypeIdentifier(rawValue: "HKQuantityTypeIdentifierWalkingAsymmetryPercentage"), "walking_asymmetry_percentage", .percent(), "%", 100),
        (HKQuantityTypeIdentifier(rawValue: "HKQuantityTypeIdentifierWalkingDoubleSupportPercentage"), "walking_double_support_percentage", .percent(), "%", 100),
        (HKQuantityTypeIdentifier(rawValue: "HKQuantityTypeIdentifierAppleSleepingWristTemperature"), "apple_sleeping_wrist_temperature", .degreeCelsius(), "degC", 1),
        (HKQuantityTypeIdentifier(rawValue: "HKQuantityTypeIdentifierAppleSleepingBreathingDisturbances"), "breathing_disturbances", .count(), "count", 1),
        (HKQuantityTypeIdentifier(rawValue: "HKQuantityTypeIdentifierBodyMass"), "weight_body_mass", .gramUnit(with: .kilo), "kg", 1),
        (HKQuantityTypeIdentifier(rawValue: "HKQuantityTypeIdentifierHeartRateRecoveryOneMinute"), "cardio_recovery", HKUnit.count().unitDivided(by: .minute()), "count/min", 1),
    ]
    // Medidas pontuais (glicose, temperatura): lidas por hora para o servidor ver a menor leitura do dia.
    private let pontuais: [(HKQuantityTypeIdentifier, String, HKUnit, String)] = [
        (.bloodGlucose, "blood_glucose", HKUnit.gramUnit(with: .milli).unitDivided(by: HKUnit.literUnit(with: .deci)), "mg/dL"),
        (.bodyTemperature, "body_temperature", .degreeCelsius(), "degC"),
        (HKQuantityTypeIdentifier(rawValue: "HKQuantityTypeIdentifierEnvironmentalAudioExposure"), "environmental_audio_exposure", .decibelAWeightedSoundPressureLevel(), "dBASPL"),
        (HKQuantityTypeIdentifier(rawValue: "HKQuantityTypeIdentifierHeadphoneAudioExposure"), "headphone_audio_exposure", .decibelAWeightedSoundPressureLevel(), "dBASPL"),
    ]
    private let pressao: [(HKQuantityTypeIdentifier, String)] = [
        (.bloodPressureSystolic, "systolic"), (.bloodPressureDiastolic, "diastolic"),
    ]
    private let freqCardiaca = HKQuantityType.quantityType(forIdentifier: .heartRate)!
    private let sono = HKCategoryType.categoryType(forIdentifier: .sleepAnalysis)!

    var tiposParaConferir: Set<HKObjectType> { tiposLeitura }

    private var tiposLeitura: Set<HKObjectType> {
        var s = Set<HKObjectType>()
        // Tipos que a versão do iOS não conhece (os mais novos) são pulados em vez de derrubar o app.
        for (id, _, _, _) in acumulados { if let t = HKQuantityType.quantityType(forIdentifier: id) { s.insert(t) } }
        for (id, _, _, _, _) in medios { if let t = HKQuantityType.quantityType(forIdentifier: id) { s.insert(t) } }
        for (id, _, _, _) in pontuais { if let t = HKQuantityType.quantityType(forIdentifier: id) { s.insert(t) } }
        for (id, _) in pressao { s.insert(HKQuantityType.quantityType(forIdentifier: id)!) }
        s.insert(freqCardiaca)
        s.insert(sono)
        s.insert(HKObjectType.workoutType())
        // ECG do Apple Watch e avisos de frequência cardíaca do relógio (tipos que só existem em aparelhos e versões compatíveis).
        s.insert(HKObjectType.electrocardiogramType())
        for id in [HKCategoryTypeIdentifier.highHeartRateEvent, .lowHeartRateEvent, .irregularHeartRhythmEvent] {
            if let t = HKObjectType.categoryType(forIdentifier: id) { s.insert(t) }
        }
        // Registro diário do app Saúde: sintomas, estado de ânimo (iOS 18) e ciclo.
        for (id, _) in Saude.sintomasLidos { if let c = HKObjectType.categoryType(forIdentifier: id) { s.insert(c) } }
        for (id, _) in Saude.cicloLido { if let c = HKObjectType.categoryType(forIdentifier: id) { s.insert(c) } }
        if #available(iOS 18.0, *) { s.insert(HKObjectType.stateOfMindType()) }
        // Medicamentos (iOS 26) pedem permissão por item e não podem entrar na lista comum de leitura: o sistema recusa e o app fecha.
        // Ficha de saúde do aparelho: sexo biológico, nascimento e tipo sanguíneo (usados no Perfil de saúde).
        for c in [HKCharacteristicTypeIdentifier.biologicalSex, .dateOfBirth, .bloodType] { if let t = HKObjectType.characteristicType(forIdentifier: c) { s.insert(t) } }
        return s
    }

    /// Um tipo sem permissão definida não derruba a coleta inteira: ele fica de fora e os demais seguem.
    static func semAutorizacao(_ erro: Error) -> Bool {
        let e = erro as NSError
        return e.domain == HKErrorDomain && (e.code == HKError.errorAuthorizationNotDetermined.rawValue || e.code == HKError.errorAuthorizationDenied.rawValue)
    }

    func pedirPermissao() async throws {
        guard disponivel else { throw ErroStudio.semSaude }
        try await loja.requestAuthorization(toShare: [], read: tiposLeitura)
    }

    /// Medicamentos (iOS 26): o app Saúde mostra a lista e a pessoa escolhe quais o Studio Health pode ler. Só roda por pedido explícito, nunca junto do pedido comum.
    @available(iOS 26.0, *)
    func pedirPermissaoMedicamentos() async throws {
        guard disponivel else { throw ErroStudio.semSaude }
        try await loja.requestPerObjectReadAuthorization(for: HKObjectType.userAnnotatedMedicationType(), predicate: nil)
    }

    // MARK: Segundo plano

    /// Avisa o iOS para acordar o app quando chegarem dados novos e, a cada aviso, envia o que mudou.
    func iniciarObservadores() {
        guard disponivel, observadores.isEmpty else { return }
        for tipo in tiposLeitura {
            guard let amostra = tipo as? HKSampleType else { continue }
            let consulta = HKObserverQuery(sampleType: amostra, predicate: nil) { _, concluir, erro in
                guard erro == nil else { concluir(); return }
                Task {
                    await Envio.sincronizar(origem: .automatica)
                    concluir()
                }
            }
            loja.execute(consulta)
            observadores.append(consulta)
            loja.enableBackgroundDelivery(for: amostra, frequency: .hourly) { _, _ in }
        }
    }

    func pararObservadores() {
        for q in observadores { loja.stop(q) }
        observadores.removeAll()
        for tipo in tiposLeitura {
            if let amostra = tipo as? HKSampleType {
                loja.disableBackgroundDelivery(for: amostra) { _, _ in }
            }
        }
    }

    // MARK: Leitura

    /// Monta as métricas dos últimos `dias` dias, no formato JSON do Health Auto Export (versão 2).
    func metricas(dias: Int) async throws -> [[String: Any]] {
        let cal = Calendar.current
        let inicio = cal.date(byAdding: .day, value: -(dias - 1), to: cal.startOfDay(for: Date()))!
        var saida: [[String: Any]] = []

        for (id, nome, unidade, rotulo) in acumulados {
            guard let tipo = HKQuantityType.quantityType(forIdentifier: id) else { continue }
            // Energia em repouso: o relógio, o iPhone e apps de balança ou de treino podem gravar a mesma hora; com mais de uma fonte a soma ficaria
            // várias vezes maior. Para ela vale a fonte de maior valor em cada hora, e nunca a soma entre fontes.
            let porFonte = nome == "basal_energy_burned"
            let pontos = try await colecao(tipo, inicio: inicio, intervalo: DateComponents(hour: 1), opcoes: porFonte ? [.cumulativeSum, .separateBySource] : .cumulativeSum) { est in
                if porFonte, let fontes = est.sources, !fontes.isEmpty {
                    return fontes.compactMap { est.sumQuantity(for: $0)?.doubleValue(for: unidade) }.max()
                }
                return est.sumQuantity()?.doubleValue(for: unidade)
            }
            if !pontos.isEmpty {
                saida.append(["name": nome, "units": rotulo, "data": pontos.map { ["date": Formato.data($0.0), "qty": arredondar($0.1)] }])
            }
        }

        for (id, nome, unidade, rotulo, fator) in medios {
            guard let tipo = HKQuantityType.quantityType(forIdentifier: id) else { continue }
            let pontos = try await colecao(tipo, inicio: inicio, intervalo: DateComponents(day: 1), opcoes: .discreteAverage) { est in
                est.averageQuantity()?.doubleValue(for: unidade)
            }
            if !pontos.isEmpty {
                saida.append(["name": nome, "units": rotulo, "data": pontos.map { ["date": Formato.data($0.0), "qty": arredondar($0.1 * fator)] }])
            }
        }

        for (id, nome, unidade, rotulo) in pontuais {
            guard let tipo = HKQuantityType.quantityType(forIdentifier: id) else { continue }
            let pontos = try await colecao(tipo, inicio: inicio, intervalo: DateComponents(hour: 1), opcoes: .discreteAverage) { est in
                est.averageQuantity()?.doubleValue(for: unidade)
            }
            if !pontos.isEmpty {
                saida.append(["name": nome, "units": rotulo, "data": pontos.map { ["date": Formato.data($0.0), "qty": arredondar($0.1)] }])
            }
        }

        let mmHg = HKUnit.millimeterOfMercury()
        var porDia: [Date: [String: Double]] = [:]
        for (id, campo) in pressao {
            let tipo = HKQuantityType.quantityType(forIdentifier: id)!
            let pontos = try await colecao(tipo, inicio: inicio, intervalo: DateComponents(day: 1), opcoes: .discreteAverage) { est in
                est.averageQuantity()?.doubleValue(for: mmHg)
            }
            for (dia, v) in pontos { porDia[dia, default: [:]][campo] = arredondar(v) }
        }
        let leituras: [[String: Any]] = porDia.keys.sorted().compactMap { dia in
            guard let sis = porDia[dia]?["systolic"], let dia2 = porDia[dia]?["diastolic"] else { return nil }
            return ["date": Formato.data(dia), "systolic": sis, "diastolic": dia2]
        }
        if !leituras.isEmpty { saida.append(["name": "blood_pressure", "units": "mmHg", "data": leituras]) }

        let bpm = HKUnit.count().unitDivided(by: .minute())
        let fc = try await colecaoFC(inicio: inicio, unidade: bpm)
        if !fc.isEmpty { saida.append(["name": "heart_rate", "units": "count/min", "data": fc]) }

        let noites = try await noitesDeSono(inicio: cal.date(byAdding: .day, value: -1, to: inicio)!)
        if !noites.isEmpty { saida.append(["name": "sleep_analysis", "units": "hr", "data": noites]) }

        return saida
    }

    /// Treinos dos últimos `dias` dias no formato do Health Auto Export (nome, início, fim, duração, distância, energia, frequência).
    func treinos(dias: Int) async throws -> [[String: Any]] {
        let cal = Calendar.current
        let inicio = cal.date(byAdding: .day, value: -(dias - 1), to: cal.startOfDay(for: Date()))!
        let lista: [HKWorkout] = try await withCheckedThrowingContinuation { cont in
            let p = HKQuery.predicateForSamples(withStart: inicio, end: Date(), options: [])
            let q = HKSampleQuery(sampleType: HKObjectType.workoutType(), predicate: p, limit: HKObjectQueryNoLimit, sortDescriptors: nil) { _, res, erro in
                if let erro = erro { if Saude.semAutorizacao(erro) { cont.resume(returning: []) } else { cont.resume(throwing: erro) }; return }
                cont.resume(returning: (res as? [HKWorkout]) ?? [])
            }
            loja.execute(q)
        }
        let bpm = HKUnit.count().unitDivided(by: .minute())
        return lista.map { t in
            var o: [String: Any] = [
                "name": Saude.nomeDoTreino(t.workoutActivityType),
                "start": Formato.data(t.startDate), "end": Formato.data(t.endDate),
                "duration": t.duration.rounded(),
            ]
            if let e = t.statistics(for: HKQuantityType.quantityType(forIdentifier: .activeEnergyBurned)!)?.sumQuantity()?.doubleValue(for: .kilocalorie()) {
                o["activeEnergyBurned"] = ["qty": arredondar(e), "units": "kcal"]
            }
            let distancias: [HKQuantityTypeIdentifier] = [.distanceWalkingRunning, .distanceCycling, .distanceSwimming]
            for id in distancias {
                if let m = t.statistics(for: HKQuantityType.quantityType(forIdentifier: id)!)?.sumQuantity()?.doubleValue(for: .meterUnit(with: .kilo)), m > 0 {
                    o["distance"] = ["qty": arredondar(m), "units": "km"]
                    break
                }
            }
            if let est = t.statistics(for: freqCardiaca), let media = est.averageQuantity()?.doubleValue(for: bpm) {
                o["heartRate"] = [
                    "avg": ["qty": media.rounded(), "units": "count/min"],
                    "min": ["qty": (est.minimumQuantity()?.doubleValue(for: bpm) ?? media).rounded(), "units": "count/min"],
                    "max": ["qty": (est.maximumQuantity()?.doubleValue(for: bpm) ?? media).rounded(), "units": "count/min"],
                ]
            }
            return o
        }
    }

    /// Acumulador simples para os dados que a consulta do ECG entrega aos poucos.
    private final class Acumulador: @unchecked Sendable { var valores: [Double] = [] }

    /// Eletrocardiogramas do Apple Watch dos últimos dias, no mesmo formato que o StudioLibre já lê (tensão em microvolts).
    /// No máximo os 20 mais recentes, para o envio não ficar grande demais.
    func ecgs(dias: Int) async throws -> [[String: Any]] {
        let cal = Calendar.current
        let inicio = cal.date(byAdding: .day, value: -(dias - 1), to: cal.startOfDay(for: Date()))!
        let lista: [HKElectrocardiogram] = try await withCheckedThrowingContinuation { cont in
            let p = HKQuery.predicateForSamples(withStart: inicio, end: Date(), options: [])
            let ordem = [NSSortDescriptor(key: HKSampleSortIdentifierStartDate, ascending: false)]
            let q = HKSampleQuery(sampleType: HKObjectType.electrocardiogramType(), predicate: p, limit: 20, sortDescriptors: ordem) { _, res, erro in
                if let erro = erro { if Saude.semAutorizacao(erro) { cont.resume(returning: []) } else { cont.resume(throwing: erro) }; return }
                cont.resume(returning: (res as? [HKElectrocardiogram]) ?? [])
            }
            loja.execute(q)
        }
        let bpm = HKUnit.count().unitDivided(by: .minute())
        var saida: [[String: Any]] = []
        for e in lista {
            guard let tensoes = try? await tensoes(de: e), !tensoes.isEmpty else { continue }   // um ECG ilegível não derruba os demais
            var o: [String: Any] = [
                "start": Formato.data(e.startDate),
                "classification": Saude.classificacaoDoECG(e.classification),
                "voltageMeasurements": tensoes.map { ["voltage": $0] },
                "numberOfVoltageMeasurements": e.numberOfVoltageMeasurements,
                "source": "Apple Watch",
            ]
            if let f = e.samplingFrequency?.doubleValue(for: HKUnit.hertz()) { o["samplingFrequency"] = f }
            if let m = e.averageHeartRate?.doubleValue(for: bpm) { o["averageHeartRate"] = m.rounded() }
            saida.append(o)
        }
        return saida
    }

    private func tensoes(de e: HKElectrocardiogram) async throws -> [Double] {
        let micro = HKUnit.voltUnit(with: .micro)
        return try await withCheckedThrowingContinuation { cont in
            let acc = Acumulador()
            let q = HKElectrocardiogramQuery(e) { _, resultado in
                switch resultado {
                case .measurement(let m):
                    if let v = m.quantity(for: .appleWatchSimilarToLeadI)?.doubleValue(for: micro) { acc.valores.append(v) }
                case .done:
                    cont.resume(returning: acc.valores)
                case .error(let erro):
                    cont.resume(throwing: erro)
                @unknown default:
                    cont.resume(returning: acc.valores)
                }
            }
            loja.execute(q)
        }
    }

    /// Mesmo vocabulário em inglês do Health Auto Export, que o servidor traduz.
    private static func classificacaoDoECG(_ c: HKElectrocardiogram.Classification) -> String {
        switch c {
        case .sinusRhythm: return "Sinus Rhythm"
        case .atrialFibrillation: return "Atrial Fibrillation"
        case .inconclusiveLowHeartRate: return "Inconclusive Low Heart Rate"
        case .inconclusiveHighHeartRate: return "Inconclusive High Heart Rate"
        case .inconclusivePoorReading: return "Inconclusive Poor Reading"
        case .inconclusiveOther: return "Inconclusive"
        case .unrecognized: return "Unrecognized"
        default: return "Not Set"
        }
    }

    /// Avisos do relógio (frequência alta, baixa ou ritmo irregular) dos últimos dias.
    func avisosDoRelogio(dias: Int) async throws -> [[String: Any]] {
        let cal = Calendar.current
        let inicio = cal.date(byAdding: .day, value: -(dias - 1), to: cal.startOfDay(for: Date()))!
        let tipos: [(HKCategoryTypeIdentifier, String)] = [
            (.highHeartRateEvent, "high_heart_rate_notification"),
            (.lowHeartRateEvent, "low_heart_rate_notification"),
            (.irregularHeartRhythmEvent, "irregular_rhythm_notification"),
        ]
        let bpm = HKUnit.count().unitDivided(by: .minute())
        var saida: [[String: Any]] = []
        for (id, nome) in tipos {
            guard let tipo = HKObjectType.categoryType(forIdentifier: id) else { continue }
            let amostras: [HKSample] = try await withCheckedThrowingContinuation { cont in
                let p = HKQuery.predicateForSamples(withStart: inicio, end: Date(), options: [])
                let q = HKSampleQuery(sampleType: tipo, predicate: p, limit: HKObjectQueryNoLimit, sortDescriptors: nil) { _, res, erro in
                    if let erro = erro { if Saude.semAutorizacao(erro) { cont.resume(returning: []) } else { cont.resume(throwing: erro) }; return }
                    cont.resume(returning: res ?? [])
                }
                loja.execute(q)
            }
            for a in amostras {
                var o: [String: Any] = ["heartNotification": nome, "start": Formato.data(a.startDate), "end": Formato.data(a.endDate)]
                if let limite = (a.metadata?[HKMetadataKeyHeartRateEventThreshold] as? HKQuantity)?.doubleValue(for: bpm) { o["threshold"] = limite }
                saida.append(o)
            }
        }
        return saida
    }

    // MARK: Registro diário (sintomas, ânimo, ciclo e medicamentos)

    static let sintomasLidos: [(HKCategoryTypeIdentifier, String)] = [
        ("Headache", "Dor de cabeça"), ("Fatigue", "Cansaço"), ("Fever", "Febre"), ("Chills", "Calafrios"), ("Dizziness", "Tontura"), ("Nausea", "Náusea"),
        ("Vomiting", "Vômito"), ("Diarrhea", "Diarreia"), ("Constipation", "Prisão de ventre"), ("Coughing", "Tosse"), ("ShortnessOfBreath", "Falta de ar"),
        ("SoreThroat", "Dor de garganta"), ("RunnyNose", "Nariz escorrendo"), ("SinusCongestion", "Nariz entupido"), ("Bloating", "Inchaço abdominal"),
        ("AbdominalCramps", "Cólica abdominal"), ("Heartburn", "Azia"), ("LossOfSmell", "Perda de olfato"), ("LossOfTaste", "Perda de paladar"),
        ("LowerBackPain", "Dor lombar"), ("GeneralizedBodyAche", "Dor no corpo"), ("ChestTightnessOrPain", "Dor ou aperto no peito"),
        ("RapidPoundingOrFlutteringHeartbeat", "Coração acelerado ou palpitação"), ("SkippedHeartbeat", "Batimento falhando"), ("Fainting", "Desmaio"),
        ("Wheezing", "Chiado no peito"), ("SleepChanges", "Alteração no sono"), ("MoodChanges", "Alteração de humor"), ("AppetiteChanges", "Alteração de apetite"),
        ("HotFlashes", "Ondas de calor"), ("NightSweats", "Suor noturno"), ("Acne", "Acne"), ("DrySkin", "Pele seca"), ("HairLoss", "Queda de cabelo"),
        ("MemoryLapse", "Lapso de memória"), ("PelvicPain", "Dor pélvica"), ("BreastPain", "Dor nas mamas"), ("BladderIncontinence", "Perda de urina"),
    ].map { (HKCategoryTypeIdentifier(rawValue: "HKCategoryTypeIdentifier" + $0.0), $0.1) }

    static let cicloLido: [(HKCategoryTypeIdentifier, String)] = [
        (.menstrualFlow, "Fluxo menstrual"), (.intermenstrualBleeding, "Sangramento fora do período"),
        (.cervicalMucusQuality, "Muco cervical"), (.ovulationTestResult, "Teste de ovulação"),
    ]

    private func amostras(_ tipo: HKSampleType, desde inicio: Date) async throws -> [HKSample] {
        try await withCheckedThrowingContinuation { cont in
            let p = HKQuery.predicateForSamples(withStart: inicio, end: Date(), options: [])
            let q = HKSampleQuery(sampleType: tipo, predicate: p, limit: HKObjectQueryNoLimit, sortDescriptors: nil) { _, res, erro in
                if let erro = erro { if Saude.semAutorizacao(erro) { cont.resume(returning: []) } else { cont.resume(throwing: erro) }; return }
                cont.resume(returning: res ?? [])
            }
            loja.execute(q)
        }
    }

    /// Sintomas, estado de ânimo, ciclo e medicamentos dos últimos dias, no formato do Health Auto Export (symptoms, stateOfMind, cycleTracking, medications).
    /// Cada grupo é lido sozinho: um tipo sem permissão ou sem suporte no aparelho fica de fora e os demais seguem.
    func registrosDiarios(dias: Int) async -> [String: [[String: Any]]] {
        let inicio = Calendar.current.date(byAdding: .day, value: -(dias - 1), to: Calendar.current.startOfDay(for: Date()))!
        var saida: [String: [[String: Any]]] = [:]

        var sintomas: [[String: Any]] = []
        for (id, nome) in Saude.sintomasLidos {
            guard let tipo = HKObjectType.categoryType(forIdentifier: id), let lista = try? await amostras(tipo, desde: inicio) else { continue }
            for a in lista {
                guard let c = a as? HKCategorySample, c.value != HKCategoryValueSeverity.notPresent.rawValue else { continue }
                let gravidade: String
                switch c.value { case HKCategoryValueSeverity.mild.rawValue: gravidade = "Leve"; case HKCategoryValueSeverity.moderate.rawValue: gravidade = "Moderado"; case HKCategoryValueSeverity.severe.rawValue: gravidade = "Intenso"; default: gravidade = "" }
                sintomas.append(["name": nome, "start": Formato.data(c.startDate), "end": Formato.data(c.endDate), "severity": gravidade])
            }
        }
        if !sintomas.isEmpty { saida["symptoms"] = sintomas }

        var ciclo: [[String: Any]] = []
        for (id, nome) in Saude.cicloLido {
            guard let tipo = HKObjectType.categoryType(forIdentifier: id), let lista = try? await amostras(tipo, desde: inicio) else { continue }
            for a in lista {
                guard let c = a as? HKCategorySample, let valor = Saude.valorDoCiclo(id, c.value) else { continue }
                ciclo.append(["name": nome, "start": Formato.data(c.startDate), "value": valor])
            }
        }
        if !ciclo.isEmpty { saida["cycleTracking"] = ciclo }

        if #available(iOS 18.0, *), let lista = try? await amostras(HKObjectType.stateOfMindType(), desde: inicio) {
            let humor: [[String: Any]] = lista.compactMap { a in
                guard let m = a as? HKStateOfMind else { return nil }
                return ["start": Formato.data(m.startDate), "kind": m.kind == .dailyMood ? "Humor do dia" : "Emoção do momento", "valence": (m.valence * 100).rounded() / 100,
                        "valenceClassification": Saude.nomeDaValencia(m.valenceClassification),
                        "labels": m.labels.map { Saude.nomeDoRotulo(String(describing: $0)) }, "associations": m.associations.map { Saude.nomeDoContexto(String(describing: $0)) }]
            }
            if !humor.isEmpty { saida["stateOfMind"] = humor }
        }

        if #available(iOS 26.0, *), let doses = await medicamentosTomados(desde: inicio), !doses.isEmpty { saida["medications"] = doses }
        return saida
    }

    private static func valorDoCiclo(_ id: HKCategoryTypeIdentifier, _ v: Int) -> String? {
        switch id {
        case .menstrualFlow, .intermenstrualBleeding:
            switch v { case 2: return "Leve"; case 3: return "Médio"; case 4: return "Intenso"; case 1: return "Não especificado"; default: return nil }
        case .cervicalMucusQuality:
            return ["Seco", "Pegajoso", "Cremoso", "Aquoso", "Clara de ovo"][safe: v - 1]
        case .ovulationTestResult:
            return ["Negativo", "Pico de hormônio luteinizante", "Indeterminado", "Pico de estrogênio"][safe: v - 1]
        default: return nil
        }
    }

    @available(iOS 18.0, *)
    private static func nomeDaValencia(_ c: HKStateOfMind.ValenceClassification) -> String {
        switch c {
        case .veryUnpleasant: return "Muito desagradável"; case .unpleasant: return "Desagradável"; case .slightlyUnpleasant: return "Um pouco desagradável"
        case .neutral: return "Neutro"; case .slightlyPleasant: return "Um pouco agradável"; case .pleasant: return "Agradável"; case .veryPleasant: return "Muito agradável"
        @unknown default: return ""
        }
    }

    private static let rotulos: [String: String] = ["amazed": "Admirado", "amused": "Divertido", "angry": "Com raiva", "annoyed": "Aborrecido", "anxious": "Ansioso", "ashamed": "Envergonhado",
        "brave": "Corajoso", "calm": "Calmo", "content": "Contente", "disappointed": "Decepcionado", "discouraged": "Desanimado", "disgusted": "Com nojo", "drained": "Esgotado",
        "embarrassed": "Constrangido", "excited": "Animado", "frustrated": "Frustrado", "grateful": "Grato", "guilty": "Culpado", "happy": "Feliz", "hopeful": "Esperançoso",
        "hopeless": "Sem esperança", "indifferent": "Indiferente", "irritated": "Irritado", "jealous": "Com ciúme", "joyful": "Alegre", "lonely": "Sozinho", "overwhelmed": "Sobrecarregado",
        "passionate": "Apaixonado", "peaceful": "Em paz", "proud": "Orgulhoso", "relieved": "Aliviado", "sad": "Triste", "scared": "Assustado", "stressed": "Estressado",
        "surprised": "Surpreso", "worried": "Preocupado", "confident": "Confiante"]
    private static let contextos: [String: String] = ["community": "Comunidade", "currentEvents": "Atualidades", "dating": "Encontros", "education": "Estudos", "family": "Família",
        "fitness": "Exercício", "friends": "Amigos", "health": "Saúde", "hobbies": "Hobbies", "identity": "Identidade", "money": "Dinheiro", "partner": "Parceiro",
        "selfCare": "Autocuidado", "spirituality": "Espiritualidade", "tasks": "Tarefas", "travel": "Viagem", "weather": "Clima", "work": "Trabalho"]
    private static func nomeDoRotulo(_ s: String) -> String { rotulos[s] ?? s }
    private static func nomeDoContexto(_ s: String) -> String { contextos[s] ?? s }

    /// Medicamentos registrados no app Saúde (iOS 26): uma linha por dose tomada ou ignorada, com o nome dado pela pessoa ou o do medicamento.
    @available(iOS 26.0, *)
    private func medicamentosTomados(desde inicio: Date) async -> [[String: Any]]? {
        guard let nomes = try? await nomesDeMedicamentos(), let lista = try? await amostras(HKObjectType.medicationDoseEventType(), desde: inicio) else { return nil }
        return lista.compactMap { a in
            guard let d = a as? HKMedicationDoseEvent else { return nil }
            let situacao: String
            switch d.logStatus {
            case .taken: situacao = "Tomado"
            case .skipped: situacao = "Ignorado"
            default: return nil
            }
            var o: [String: Any] = ["displayText": nomes[d.medicationConceptIdentifier] ?? "Medicamento", "start": Formato.data(d.startDate), "status": situacao]
            if let q = d.doseQuantity { o["dosage"] = q }
            return o
        }
    }

    @available(iOS 26.0, *)
    private func nomesDeMedicamentos() async throws -> [HKHealthConceptIdentifier: String] {
        try await withCheckedThrowingContinuation { (cont: CheckedContinuation<[HKHealthConceptIdentifier: String], Error>) in
            let achados = Acumulador2()
            let q = HKUserAnnotatedMedicationQuery(predicate: nil, limit: HKObjectQueryNoLimit) { _, resultado, concluido, erro in
                if let erro = erro { if Saude.semAutorizacao(erro) { cont.resume(returning: [:]) } else { cont.resume(throwing: erro) }; return }
                if let r = resultado { achados.nomes[r.medication.identifier] = (r.nickname?.isEmpty == false ? r.nickname : nil) ?? r.medication.displayText }
                if concluido { cont.resume(returning: achados.nomes) }
            }
            loja.execute(q)
        }
    }
    @available(iOS 26.0, *)
    private final class Acumulador2: @unchecked Sendable { var nomes: [HKHealthConceptIdentifier: String] = [:] }

    private static func nomeDoTreino(_ t: HKWorkoutActivityType) -> String {
        switch t {
        case .running: return "Running"
        case .walking: return "Walking"
        case .cycling: return "Cycling"
        case .swimming: return "Swimming"
        case .hiking: return "Hiking"
        case .yoga: return "Yoga"
        case .functionalStrengthTraining, .traditionalStrengthTraining: return "Strength Training"
        case .highIntensityIntervalTraining: return "HIIT"
        case .elliptical: return "Elliptical"
        case .rowing: return "Rowing"
        case .dance, .socialDance: return "Dance"
        default: return "Workout"
        }
    }

    private func arredondar(_ v: Double) -> Double { (v * 100).rounded() / 100 }

    private func colecao(_ tipo: HKQuantityType, inicio: Date, intervalo: DateComponents, opcoes: HKStatisticsOptions,
                         valor: @escaping (HKStatistics) -> Double?) async throws -> [(Date, Double)] {
        try await withCheckedThrowingContinuation { cont in
            let q = HKStatisticsCollectionQuery(quantityType: tipo, quantitySamplePredicate: nil, options: opcoes,
                                                anchorDate: inicio, intervalComponents: intervalo)
            q.initialResultsHandler = { _, resultado, erro in
                if let erro = erro { if Saude.semAutorizacao(erro) { cont.resume(returning: []) } else { cont.resume(throwing: erro) }; return }
                var itens: [(Date, Double)] = []
                resultado?.enumerateStatistics(from: inicio, to: Date()) { est, _ in
                    if let v = valor(est) { itens.append((est.startDate, v)) }
                }
                cont.resume(returning: itens)
            }
            loja.execute(q)
        }
    }

    private func colecaoFC(inicio: Date, unidade: HKUnit) async throws -> [[String: Any]] {
        try await withCheckedThrowingContinuation { cont in
            let q = HKStatisticsCollectionQuery(quantityType: freqCardiaca, quantitySamplePredicate: nil,
                                                options: [.discreteAverage, .discreteMin, .discreteMax],
                                                anchorDate: inicio, intervalComponents: DateComponents(hour: 1))
            q.initialResultsHandler = { _, resultado, erro in
                if let erro = erro { if Saude.semAutorizacao(erro) { cont.resume(returning: []) } else { cont.resume(throwing: erro) }; return }
                var itens: [[String: Any]] = []
                resultado?.enumerateStatistics(from: inicio, to: Date()) { est, _ in
                    guard let media = est.averageQuantity()?.doubleValue(for: unidade) else { return }
                    let minimo = est.minimumQuantity()?.doubleValue(for: unidade) ?? media
                    let maximo = est.maximumQuantity()?.doubleValue(for: unidade) ?? media
                    itens.append(["date": Formato.data(est.startDate), "Min": minimo.rounded(), "Avg": media.rounded(), "Max": maximo.rounded()])
                }
                cont.resume(returning: itens)
            }
            loja.execute(q)
        }
    }

    /// Soma o sono por noite (a noite pertence ao dia em que termina), em horas.
    private func noitesDeSono(inicio: Date) async throws -> [[String: Any]] {
        let amostras: [HKCategorySample] = try await withCheckedThrowingContinuation { cont in
            let p = HKQuery.predicateForSamples(withStart: inicio, end: Date(), options: [])
            let q = HKSampleQuery(sampleType: sono, predicate: p, limit: HKObjectQueryNoLimit, sortDescriptors: nil) { _, res, erro in
                if let erro = erro { if Saude.semAutorizacao(erro) { cont.resume(returning: []) } else { cont.resume(throwing: erro) }; return }
                cont.resume(returning: (res as? [HKCategorySample]) ?? [])
            }
            loja.execute(q)
        }
        struct Noite { var inicio = Date.distantFuture; var fim = Date.distantPast; var dormiu = 0.0; var profundo = 0.0; var rem = 0.0; var leve = 0.0; var cama = 0.0; var primeiroSono = Date.distantFuture; var ultimoSono = Date.distantPast; var acordados: [(Date, Date)] = [] }
        var noites: [Date: Noite] = [:]
        let cal = Calendar.current
        for a in amostras {
            let horas = a.endDate.timeIntervalSince(a.startDate) / 3600
            let dia = cal.startOfDay(for: a.endDate)
            var n = noites[dia] ?? Noite()
            n.inicio = min(n.inicio, a.startDate)
            n.fim = max(n.fim, a.endDate)
            switch HKCategoryValueSleepAnalysis(rawValue: a.value) {
            case .inBed: n.cama += horas
            case .asleepDeep: n.profundo += horas; n.dormiu += horas
            case .asleepREM: n.rem += horas; n.dormiu += horas
            case .asleepCore: n.leve += horas; n.dormiu += horas
            case .asleepUnspecified: n.dormiu += horas
            case .awake: n.acordados.append((a.startDate, a.endDate))
            default: break
            }
            switch HKCategoryValueSleepAnalysis(rawValue: a.value) {
            case .asleepDeep, .asleepREM, .asleepCore, .asleepUnspecified:
                n.primeiroSono = min(n.primeiroSono, a.startDate); n.ultimoSono = max(n.ultimoSono, a.endDate)
            default: break
            }
            noites[dia] = n
        }
        return noites.keys.sorted().compactMap { dia in
            let n = noites[dia]!
            guard n.dormiu > 0 || n.cama > 0 else { return nil }
            // Interrupções: só o tempo acordado entre o primeiro e o último período de sono, sem contar antes de dormir nem depois de acordar.
            let entre = n.acordados.filter { $0.0 >= n.primeiroSono && $0.1 <= n.ultimoSono && $0.1.timeIntervalSince($0.0) >= 60 }
            let acordado = entre.reduce(0.0) { $0 + $1.1.timeIntervalSince($1.0) / 3600 }
            var saida: [String: Any] = [
                "date": Formato.data(dia), "sleepStart": Formato.data(n.inicio), "sleepEnd": Formato.data(n.fim),
                "totalSleep": arredondar(n.dormiu), "deep": arredondar(n.profundo), "rem": arredondar(n.rem),
                "core": arredondar(n.leve), "inBed": arredondar(n.cama),
            ]
            if n.dormiu > 0 {
                saida["asleepStart"] = Formato.data(n.primeiroSono)
                saida["awake"] = arredondar(acordado)
                saida["awakeCount"] = entre.count
            }
            return saida
        }
    }

    /// Resumo de hoje para a tela Saúde.
    func resumoDeHoje() async -> [(String, String)] {
        var linhas: [(String, String)] = []
        guard let met = try? await metricas(dias: 1) else { return linhas }
        func soma(_ nome: String) -> Double? {
            guard let m = met.first(where: { ($0["name"] as? String) == nome }), let d = m["data"] as? [[String: Any]] else { return nil }
            return d.compactMap { $0["qty"] as? Double }.reduce(0, +)
        }
        func ultimo(_ nome: String) -> Double? {
            guard let m = met.first(where: { ($0["name"] as? String) == nome }), let d = m["data"] as? [[String: Any]] else { return nil }
            return d.last?["qty"] as? Double
        }
        if let v = soma("step_count") { linhas.append(("Passos", String(Int(v)))) }
        if let v = soma("active_energy") { linhas.append(("Energia ativa", "\(Int(v)) kcal")) }
        if let v = ultimo("resting_heart_rate") { linhas.append(("Frequência em repouso", "\(Int(v)) bpm")) }
        if let v = ultimo("heart_rate_variability") { linhas.append(("Variabilidade", "\(Int(v)) ms")) }
        if let v = ultimo("blood_glucose") { linhas.append(("Glicose", "\(Int(v)) mg/dL")) }
        if let v = ultimo("body_temperature") { linhas.append(("Temperatura", String(format: "%.1f °C", v))) }
        if let m = met.first(where: { ($0["name"] as? String) == "blood_pressure" }),
           let d = m["data"] as? [[String: Any]], let sis = d.last?["systolic"] as? Double, let dia = d.last?["diastolic"] as? Double {
            linhas.append(("Pressão arterial", "\(Int(sis)) por \(Int(dia)) mmHg"))
        }
        if let n = try? await treinos(dias: 1).count, n > 0 { linhas.append(("Treinos", String(n))) }
        if let m = met.first(where: { ($0["name"] as? String) == "sleep_analysis" }),
           let d = m["data"] as? [[String: Any]], let h = d.last?["totalSleep"] as? Double {
            let total = Int((h * 60).rounded())
            linhas.append(("Sono da última noite", total >= 60 ? String(format: "%dh%02dmin", total / 60, total % 60) : "\(total)min"))
        }
        return linhas
    }
}

enum Formato {
    private static let formatador: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd HH:mm:ss Z"
        return f
    }()
    static func data(_ d: Date) -> String { formatador.string(from: d) }
}

enum ErroStudio: LocalizedError {
    case semSaude, semToken, enderecoInvalido, recusado(Int), tokenRecusado(String), semDados, sessaoExpirada

    var errorDescription: String? {
        switch self {
        case .semSaude: return "Este aparelho não oferece o app Saúde."
        case .semToken: return "Entre na sua conta, pelo menu Conta, para coletar os dados."
        case .enderecoInvalido: return "O endereço do servidor não é válido. Atualize o app."
        case .recusado(let c): return "O servidor recusou a coleta (código \(c)). Tente de novo mais tarde."
        case .sessaoExpirada: return "Sua sessão neste aparelho terminou. Entre de novo para continuar coletando."
        case .tokenRecusado(let m): return "O servidor não aceitou a coleta: \(m). Entre de novo na sua conta."
        case .semDados: return "Não há dados de saúde para coletar. Confira a permissão do app Saúde."
        }
    }
}

private extension Array {
    subscript(safe i: Int) -> Element? { indices.contains(i) ? self[i] : nil }
}
