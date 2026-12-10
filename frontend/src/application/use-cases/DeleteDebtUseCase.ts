import type { IDashboardRepository } from '../../domain/repositories/IDashboardRepository';

export class DeleteDebtUseCase {
  private readonly repository: IDashboardRepository;

  constructor(repository: IDashboardRepository) {
    this.repository = repository;
  }

  async execute(id: string): Promise<void> {
    await this.repository.deleteDebt(id);
  }
}
