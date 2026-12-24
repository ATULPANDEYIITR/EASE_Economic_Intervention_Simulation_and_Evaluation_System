#include <algorithm>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>

namespace ease {

struct Scenario {
    double population = 50000.0;
    double mean_income = 180000.0;
    double income_std_dev = 90000.0;
    double poverty_line = 120000.0;
    double transfer = 24000.0;
    double take_up_rate = 0.80;
    double administration_rate = 0.08;
    double fixed_admin_cost = 500000.0;
};

struct PovertyMetrics {
    double headcount = 0.0;
    double poverty_gap = 0.0;
};

double normal_cdf(double value) {
    return 0.5 * std::erfc(-value / std::sqrt(2.0));
}

PovertyMetrics poverty_metrics(
    double mean, double standard_deviation, double poverty_line,
    double transfer = 0.0
) {
    if (mean <= 0.0 || standard_deviation < 0.0 || poverty_line <= 0.0 ||
        transfer < 0.0) {
        throw std::invalid_argument("Income, dispersion, poverty line, or transfer is invalid.");
    }
    const double threshold = poverty_line - transfer;
    if (threshold <= 0.0) {
        return {};
    }

    double probability = 0.0;
    double truncated_mean = 0.0;
    if (standard_deviation <= 1e-12) {
        if (mean < threshold) {
            probability = 1.0;
            truncated_mean = mean;
        }
    } else {
        const double variance_ratio = std::pow(standard_deviation / mean, 2.0);
        const double log_variance = std::log1p(variance_ratio);
        const double log_sigma = std::sqrt(log_variance);
        const double log_mu = std::log(mean) - log_variance / 2.0;
        const double score = (std::log(threshold) - log_mu) / log_sigma;
        probability = normal_cdf(score);
        truncated_mean = mean * normal_cdf(score - log_sigma);
    }

    const double gap = std::max(
        0.0, (threshold * probability - truncated_mean) / poverty_line
    );
    return {probability, std::min(1.0, gap)};
}

void validate(const Scenario& scenario) {
    if (!std::isfinite(scenario.population) || scenario.population < 1.0 ||
        scenario.population > 2000000.0 ||
        scenario.mean_income <= 0.0 || scenario.income_std_dev < 0.0 ||
        scenario.poverty_line <= 0.0 || scenario.transfer < 0.0 ||
        scenario.take_up_rate < 0.0 || scenario.take_up_rate > 1.0 ||
        scenario.administration_rate < 0.0 || scenario.administration_rate > 1.0 ||
        scenario.fixed_admin_cost < 0.0) {
        throw std::invalid_argument("Scenario values are outside supported ranges.");
    }
}

int self_test() {
    const auto baseline = poverty_metrics(80000.0, 0.0, 100000.0);
    const auto treated = poverty_metrics(80000.0, 0.0, 100000.0, 100000.0);
    if (std::abs(baseline.headcount - 1.0) > 1e-12 ||
        std::abs(baseline.poverty_gap - 0.2) > 1e-12 ||
        treated.headcount != 0.0 || treated.poverty_gap != 0.0) {
        std::cerr << "C++ model self-test failed.\n";
        return 1;
    }
    std::cout << "C++ model self-test passed.\n";
    return 0;
}

}  // namespace ease

int main(int argc, char* argv[]) {
    try {
        if (argc > 1 && std::string(argv[1]) == "--self-test") {
            return ease::self_test();
        }
        if (argc > 1 && std::string(argv[1]) == "--help") {
            std::cout << "EASE reference calculator\n"
                      << "Usage: ease_cli [--help|--self-test]\n";
            return 0;
        }
        if (argc > 1) {
            std::cerr << "Unknown argument. Use --help.\n";
            return 2;
        }

        const ease::Scenario scenario;
        ease::validate(scenario);
        const auto baseline = ease::poverty_metrics(
            scenario.mean_income, scenario.income_std_dev, scenario.poverty_line
        );
        const auto recipient = ease::poverty_metrics(
            scenario.mean_income, scenario.income_std_dev, scenario.poverty_line,
            scenario.transfer
        );
        const double post_headcount =
            (1.0 - scenario.take_up_rate) * baseline.headcount +
            scenario.take_up_rate * recipient.headcount;
        const double transfer_outlay =
            scenario.population * scenario.take_up_rate * scenario.transfer;
        const double total_public_cost =
            transfer_outlay * (1.0 + scenario.administration_rate) +
            scenario.fixed_admin_cost;

        std::cout << std::fixed << std::setprecision(2);
        std::cout << "EASE | C++ reference calculation\n";
        std::cout << "Baseline poverty rate:     " << baseline.headcount * 100.0 << "%\n";
        std::cout << "Post-transfer poverty:     " << post_headcount * 100.0 << "%\n";
        std::cout << "Poverty reduction:         "
                  << (baseline.headcount - post_headcount) * 100.0 << " pp\n";
        std::cout << "Estimated public cost:     " << total_public_cost << "\n";
        std::cout << "Note: deterministic reference; use Python for Monte Carlo ranges.\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "EASE error: " << error.what() << '\n';
        return 2;
    }
}
